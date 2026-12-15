"""Routes. Paths are always relative to the photos root; host paths never leave the API."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Response, status
from sqlalchemy import ColumnElement, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from cull.api.descriptions import install as install_descriptions
from cull.api.hosts import install as install_host_check
from cull.api.metrics import install as install_metrics
from cull.api.schemas import (
    ExportFailure,
    ExportFiles,
    ExportOut,
    FolderList,
    FolderOut,
    JobCreate,
    JobCreated,
    JobDetail,
    JobOut,
    MetricsOut,
    OverrideBatch,
    OverrideChange,
    PhotoOut,
    PhotoPatch,
)
from cull.config import Config
from cull.db import Job, Override, Photo
from cull.deps import Deps
from cull.export import JobNotDone, export_job
from cull.jobs import create_job, effective_label
from cull.logs import get_logger
from cull.models import Label
from cull.paths import InvalidJobPath, JobFolderNotFound, from_host, resolve_job_path
from cull.pipeline import count_photos, skipped_folder
from cull.worker.actors import prepare_job

MAX_PAGE = 500
# Files looked at per folder when counting photos for the list (about 1.5 s through Docker).
FOLDER_SCAN_LIMIT = 10_000
# Time for counting all folders of one listing; the rest show an unknown count.
FOLDER_LIST_BUDGET_S = 1.5
FOLDER_BUDGET_S = 0.25  # one huge folder (~/Library) must not use up the rest's time

log = get_logger("cull.api")

_label_expr: ColumnElement[Any] = func.coalesce(Override.label, Photo.label)


def _photo_out(p: Photo, o: Override | None) -> PhotoOut:
    metrics = None
    if p.sharpness is not None:
        metrics = MetricsOut(
            sharpness=p.sharpness,
            highlights=p.highlights or 0.0,
            shadows=p.shadows or 0.0,
            faces=p.faces or 0,
            eyes_closed=p.eyes_closed or 0,
            face_sharpness=p.face_sharpness,
        )
    label = effective_label(p, o)
    return PhotoOut(
        id=p.id,
        job_id=p.job_id,
        rel_path=p.rel_path,
        status=p.status,
        captured_at=p.captured_at,
        metrics=metrics,
        series_id=p.series_id,
        best_in_series=p.best_in_series,
        auto_label=Label(p.label) if p.label else None,
        manual_label=Label(o.label) if o else None,
        label=Label(label) if label else None,
        reasons=p.reasons,
        error=p.error,
    )


def _photos_query() -> Any:
    return select(Photo, Override).outerjoin(Override, Override.photo_path == Photo.photo_path)


def _get_photo(s: Session, photo_id: UUID) -> tuple[Photo, Override | None]:
    row = s.execute(_photos_query().where(Photo.id == photo_id)).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "photo not found")
    return row[0], row[1]


def _apply_overrides(s: Session, changes: list[OverrideChange]) -> list[PhotoOut]:
    """Apply all changes in the session's transaction; any unknown photo aborts everything."""
    photos = [_get_photo(s, c.photo_id)[0] for c in changes]  # 404 before any write
    for photo, change in zip(photos, changes, strict=True):
        if change.label is None:
            s.execute(delete(Override).where(Override.photo_path == photo.photo_path))
        else:
            stmt = insert(Override).values(photo_path=photo.photo_path, label=change.label.value)
            s.execute(
                stmt.on_conflict_do_update(
                    index_elements=[Override.photo_path],
                    set_={"label": stmt.excluded.label, "updated_at": func.now()},
                )
            )
    s.commit()
    return [_photo_out(*_get_photo(s, c.photo_id)) for c in changes]


def _job_out(job: Job) -> dict[str, Any]:
    return {k: getattr(job, k) for k in JobOut.model_fields}


def _resolve_or_http(root: Path, rel: str) -> Path:
    try:
        return resolve_job_path(root, rel)
    except InvalidJobPath as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    except JobFolderNotFound as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    except (OSError, ValueError) as e:  # a name the file system refuses (too long, odd bytes)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "path is not a folder path") from e


NO_ACCESS = "brak dostępu do tego folderu (macOS: Ustawienia → Prywatność → Docker)"


def list_folders(root: Path, rel: str, top: frozenset[str] = frozenset()) -> FolderList:
    """Subfolders of `rel` (the root itself when empty), with recursive photo counts.

    `top` names whole top folders (the home folder): listed, but never analysed as one session.
    """
    base = root.resolve()
    folder = base if rel == "" else _resolve_or_http(root, rel)
    here = folder.relative_to(base).as_posix() if folder != base else ""
    try:
        entries = list(folder.iterdir())
    except PermissionError as e:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NO_ACCESS) from e
    subdirs = sorted(
        # Symlinked folders are skipped: a link may point outside, even at the whole disk.
        (
            d
            for d in entries
            if d.is_dir()
            and not d.is_symlink()
            and not skipped_folder(d.name)
            and not (here in top and d.name == "Library")  # Finder hides ~/Library too
        ),
        key=lambda d: d.name,
    )
    deadline = time.monotonic() + FOLDER_LIST_BUDGET_S
    return FolderList(
        path=here,
        analysable=here != "" and here not in top,
        folders=[
            FolderOut(
                name=d.name,
                path=d.relative_to(base).as_posix(),
                photos=n,
                complete=done,
                analysable=d.relative_to(base).as_posix() not in top,
            )
            for d in subdirs
            for n, done in [
                count_photos(
                    d, FOLDER_SCAN_LIMIT, min(deadline, time.monotonic() + FOLDER_BUDGET_S)
                )
            ]
        ],
    )


def create_app(deps: Deps, cfg: Config) -> FastAPI:
    app = FastAPI(title="cull", description="Local photo culling: jobs, photos, decisions.")
    install_metrics(app, deps)
    install_host_check(app)
    install_descriptions(app, deps)

    @app.get("/folders/resolve")
    def resolve_folder(host_path: str) -> dict[str, str]:
        """A folder path pasted from Finder, as a path for /folders and POST /jobs."""
        roots = deps.settings.host_roots
        if not roots:
            raise HTTPException(status.HTTP_409_CONFLICT, "wklejanie ścieżki nie jest tu dostępne")
        try:
            rel = from_host(host_path, roots)
            resolve_job_path(deps.settings.photos_root, rel)
        except InvalidJobPath as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
        except JobFolderNotFound as e:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "nie ma takiego folderu") from e
        except PermissionError as e:
            raise HTTPException(status.HTTP_403_FORBIDDEN, NO_ACCESS) from e
        except (OSError, ValueError) as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "to nie wygląda na ścieżkę") from e
        return {"path": rel}

    @app.get("/folders")
    def get_folders(path: str = "") -> FolderList:
        return list_folders(deps.settings.photos_root, path, frozenset(deps.settings.host_roots))

    @app.post("/jobs", status_code=status.HTTP_202_ACCEPTED)
    def post_job(body: JobCreate) -> JobCreated:
        root = deps.settings.photos_root
        folder = _resolve_or_http(root, body.path)
        if folder.relative_to(root.resolve()).as_posix() in deps.settings.host_roots:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "wybierz folder z sesją, nie cały folder domowy",
            )
        with deps.sessions() as s:
            job_id = create_job(s, folder.relative_to(root.resolve()).as_posix(), cfg)
        prepare_job.send(str(job_id))
        return JobCreated(id=job_id)

    @app.get("/jobs")
    def list_jobs() -> list[JobOut]:
        with deps.sessions() as s:
            jobs = s.scalars(select(Job).order_by(Job.created_at.desc()))
            return [JobOut(**_job_out(j)) for j in jobs]

    @app.get("/jobs/{job_id}")
    def get_job(job_id: UUID) -> JobDetail:
        with deps.sessions() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
            rows = s.execute(
                select(_label_expr, func.count())
                .select_from(Photo)
                .outerjoin(Override, Override.photo_path == Photo.photo_path)
                .where(Photo.job_id == job_id)
                .group_by(_label_expr)
            )
            counts = {lbl.value: 0 for lbl in Label}
            counts.update({label: n for label, n in rows if label is not None})
            return JobDetail(**_job_out(job), counts=counts)

    @app.post("/jobs/{job_id}/export")
    def post_export(job_id: UUID) -> ExportOut:
        """Create .xmp sidecars next to the photos. Existing .xmp files are never overwritten."""
        if not deps.settings.export_enabled:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "export is disabled in this environment")
        with deps.sessions() as s:
            try:
                r = export_job(s, job_id, deps.settings.export_root)
            except LookupError as e:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found") from e
            except JobNotDone as e:
                raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
        log.info(
            "xmp_exported",
            job_id=str(job_id),
            written=len(r.written),
            skipped_exists=len(r.skipped_exists),
            skipped_error=len(r.skipped_error),
            failed=len(r.failed),
        )
        files = ExportFiles(
            written=r.written,
            skipped_exists=r.skipped_exists,
            skipped_error=r.skipped_error,
            failed=[ExportFailure(path=p, error=e) for p, e in r.failed],
        )
        return ExportOut(
            written=len(r.written),
            skipped_exists=len(r.skipped_exists),
            skipped_error=len(r.skipped_error),
            failed=len(r.failed),
            files=files,
        )

    @app.get("/photos")
    def list_photos(
        job_id: UUID | None = None,
        label: Label | None = None,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 100,
        offset: Annotated[int, Query(ge=0)] = 0,
        order: Literal["path", "captured"] = "path",
    ) -> list[PhotoOut]:
        q = _photos_query()
        if job_id is not None:
            q = q.where(Photo.job_id == job_id)
        if label is not None:
            q = q.where(_label_expr == label.value)
        keys = [Photo.rel_path, Photo.id]
        if order == "captured":  # time order; photos without EXIF time go last, by path
            keys.insert(0, Photo.captured_at.asc().nulls_last())  # type: ignore[arg-type]
        q = q.order_by(*keys).limit(limit).offset(offset)
        with deps.sessions() as s:
            return [_photo_out(p, o) for p, o in s.execute(q)]

    @app.get("/photos/{photo_id}")
    def get_photo(photo_id: UUID) -> PhotoOut:
        with deps.sessions() as s:
            return _photo_out(*_get_photo(s, photo_id))

    @app.patch("/photos/{photo_id}")
    def patch_photo(photo_id: UUID, body: PhotoPatch) -> PhotoOut:
        """Set or clear (null) the manual decision. It belongs to the file, not to this job."""
        with deps.sessions() as s:
            (out,) = _apply_overrides(
                s, [OverrideChange(photo_id=photo_id, label=body.manual_label)]
            )
            return out

    @app.post("/overrides")
    def post_overrides(body: OverrideBatch) -> list[PhotoOut]:
        """Several decisions in one transaction (a burst keypress): all are stored or none."""
        with deps.sessions() as s:
            return _apply_overrides(s, body.changes)

    def _image(photo_id: UUID, kind: str) -> Response:
        with deps.sessions() as s:
            photo, _ = _get_photo(s, photo_id)
        key = photo.thumb_key if kind == "thumbnail" else photo.preview_key
        try:
            if key is None:
                raise KeyError(kind)
            data = deps.storage.get(key)
        except KeyError as e:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{kind} not available") from e
        return Response(content=data, media_type="image/jpeg")

    @app.get("/photos/{photo_id}/thumbnail", response_class=Response)
    def thumbnail(photo_id: UUID) -> Response:
        return _image(photo_id, "thumbnail")

    @app.get("/photos/{photo_id}/preview", response_class=Response)
    def preview(photo_id: UUID) -> Response:
        return _image(photo_id, "preview")

    @app.get("/healthz")
    def healthz(response: Response) -> dict[str, str]:
        try:
            with deps.sessions() as s:
                s.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
        redis_ok = deps.redis_ping()
        if not (db_ok and redis_ok):
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"db": "ok" if db_ok else "down", "redis": "ok" if redis_ok else "down"}

    return app
