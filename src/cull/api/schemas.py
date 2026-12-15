from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from cull.models import Label


class JobCreate(BaseModel):
    path: str  # folder relative to the photos root


class JobCreated(BaseModel):
    id: UUID


class JobOut(BaseModel):
    id: UUID
    path: str
    status: str
    total: int
    done: int
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class JobDetail(JobOut):
    counts: dict[str, int]  # per effective label


class MetricsOut(BaseModel):
    sharpness: float
    highlights: float
    shadows: float
    faces: int
    eyes_closed: int
    face_sharpness: float | None


class PhotoOut(BaseModel):
    id: UUID
    job_id: UUID
    rel_path: str
    status: str
    captured_at: datetime | None
    metrics: MetricsOut | None
    series_id: int | None
    best_in_series: bool
    auto_label: Label | None
    manual_label: Label | None
    label: Label | None  # manual if set, else automatic
    reasons: list[str]
    error: str | None


class PhotoPatch(BaseModel):
    manual_label: Label | None


class FolderOut(BaseModel):
    name: str
    path: str  # relative to the photos root; usable as POST /jobs {"path": ...}
    photos: int  # what a job on this folder would analyse (recursive, RAW+JPG pair = 1)
    complete: bool = True  # False: counting stopped early, `photos` is a lower bound
    analysable: bool = True  # False for a whole top folder such as the home folder


class FolderList(BaseModel):
    path: str
    folders: list[FolderOut]
    analysable: bool = True  # can this folder itself be analysed


class OverrideChange(BaseModel):
    photo_id: UUID
    label: Label | None  # null clears the manual decision


class OverrideBatch(BaseModel):
    changes: list[OverrideChange] = Field(min_length=1, max_length=1000)


class ExportFailure(BaseModel):
    path: str
    error: str


class ExportFiles(BaseModel):
    written: list[str]
    skipped_exists: list[str]
    skipped_error: list[str]
    failed: list[ExportFailure]


class ExportOut(BaseModel):
    written: int
    skipped_exists: int
    skipped_error: int
    failed: int
    files: ExportFiles


class VisionStatus(BaseModel):
    available: bool
    model: str | None
    reason: str | None  # why not, when unavailable


class DescriptionOut(BaseModel):
    photo_id: UUID
    status: Literal["pending", "done", "error"]
    make: str | None
    model: str | None
    confidence: Literal["low", "medium", "high"] | None  # null: no car in the photo
    caption: str | None
    edited: bool
    vision_model: str | None
    error: str | None


_CarName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]


class DescriptionEdit(BaseModel):
    make: _CarName | None
    model: _CarName | None
    # 2200 characters is Instagram's caption limit.
    caption: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2200)]


class DescriptionsQueued(BaseModel):
    queued: int


class DescriptionsStopped(BaseModel):
    stopped: int
