"""Job folders are given relative to the photos root; nothing may escape it."""

from __future__ import annotations

import posixpath
import unicodedata
from pathlib import Path, PurePosixPath

MAX_PATH = 4096


class InvalidJobPath(ValueError):
    pass


class JobFolderNotFound(LookupError):
    pass


def resolve_job_path(root: Path, rel: str) -> Path:
    """Resolve `rel` (relative to root) to an existing folder strictly inside root."""
    if "\x00" in rel or len(rel) > MAX_PATH:
        raise InvalidJobPath("path is not a folder path")
    if not rel.strip() or PurePosixPath(rel).is_absolute():
        raise InvalidJobPath(f"path must be a folder relative to the photos root: {rel!r}")
    base = root.resolve()
    target = (base / rel).resolve()  # follows symlinks, so a link pointing outside is caught
    if target == base or not target.is_relative_to(base):
        raise InvalidJobPath(f"path is outside the photos root: {rel!r}")
    if not target.is_dir():
        raise JobFolderNotFound(f"folder not found: {rel!r}")
    return target


def photo_key(job_path: str, rel_path: str) -> str:
    """Stable id of a file across jobs: its POSIX path relative to the photos root, in NFC.

    macOS often stores Polish letters decomposed (NFD: o + combining acute) while typed input is
    composed (NFC); both open the same file, so the key must not depend on the form.
    """
    return unicodedata.normalize("NFC", posixpath.normpath(posixpath.join(job_path, rel_path)))


def from_host(pasted: str, roots: dict[str, Path]) -> str:
    """A path as copied in Finder (`/Users/me/Desktop/Sesja`) as a job path (`Mac/Desktop/Sesja`).

    Pure: existence is checked later by resolve_job_path, which also stops symlink escapes.
    """
    text = pasted.strip().strip("'\"").strip()
    if "\x00" in text or len(text) > MAX_PATH:
        raise InvalidJobPath("to nie wygląda na ścieżkę folderu")
    home = roots.get("Mac")
    if text.startswith("~/") or text == "~":
        if home is None:
            raise InvalidJobPath("ścieżka z ~ wymaga folderu Mac")
        text = str(home) + text[1:]
    if not text.startswith("/"):
        raise InvalidJobPath("wklej pełną ścieżkę, tak jak kopiuje ją Finder: /Users/…")
    host = PurePosixPath(unicodedata.normalize("NFC", posixpath.normpath(text)))
    # The deepest root wins, so a root inside another one is reachable.
    for name, root in sorted(roots.items(), key=lambda r: len(r[1].parts), reverse=True):
        base = PurePosixPath(unicodedata.normalize("NFC", str(root)))
        if host == base or host.is_relative_to(base):
            return str(PurePosixPath(name, host.relative_to(base)))
    names = ", ".join(f"{r} (w cullu: {n})" for n, r in roots.items())
    raise InvalidJobPath(f"cull widzi tylko te foldery: {names}")
