"""Job folders are given relative to the photos root; nothing may escape it."""

from __future__ import annotations

import posixpath
import unicodedata
from pathlib import Path, PurePosixPath


class InvalidJobPath(ValueError):
    pass


class JobFolderNotFound(LookupError):
    pass


def resolve_job_path(root: Path, rel: str) -> Path:
    """Resolve `rel` (relative to root) to an existing folder strictly inside root."""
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
