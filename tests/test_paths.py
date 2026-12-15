import unicodedata
from pathlib import Path

import pytest

from cull.paths import InvalidJobPath, JobFolderNotFound, from_host, photo_key, resolve_job_path


@pytest.mark.parametrize("rel", ["../etc", "/etc", "a/../../b", "", "."])
def test_rejects_paths_outside_root(tmp_path: Path, rel: str) -> None:
    (tmp_path / "a").mkdir()
    with pytest.raises(InvalidJobPath):
        resolve_job_path(tmp_path, rel)


def test_rejects_symlink_escaping_root(tmp_path: Path) -> None:
    root = tmp_path / "photos"
    root.mkdir()
    (tmp_path / "outside").mkdir()
    (root / "ln").symlink_to(tmp_path / "outside")
    with pytest.raises(InvalidJobPath):
        resolve_job_path(root, "ln")


def test_missing_folder_or_file_is_not_found(tmp_path: Path) -> None:
    (tmp_path / "file.jpg").write_bytes(b"")
    with pytest.raises(JobFolderNotFound):
        resolve_job_path(tmp_path, "nope")
    with pytest.raises(JobFolderNotFound):
        resolve_job_path(tmp_path, "file.jpg")


def test_accepts_nested_unicode_folder(tmp_path: Path) -> None:
    d = tmp_path / "Wesele Ania i Łukasz" / "ceremonia"
    d.mkdir(parents=True)
    assert resolve_job_path(tmp_path, "Wesele Ania i Łukasz/ceremonia") == d.resolve()


def test_photo_key_normalizes() -> None:
    assert photo_key("Wesele Ania i Łukasz/", "./a/DSC 0001.ARW") == (
        "Wesele Ania i Łukasz/a/DSC 0001.ARW"
    )


def test_photo_key_is_unicode_normalized() -> None:
    import unicodedata

    nfc = "Łódź ślub"
    nfd = unicodedata.normalize("NFD", nfc)
    assert nfd != nfc  # ó and ś decompose, Ł does not
    assert photo_key(nfd, unicodedata.normalize("NFD", "zdjęcie.ARW")) == photo_key(
        nfc, "zdjęcie.ARW"
    )
    assert photo_key(nfd, "a.ARW") == unicodedata.normalize("NFC", photo_key(nfd, "a.ARW"))


# Two roots on purpose: compose has one (Mac), but the conversion must work for several.
ROOTS = {"Mac": Path("/Users/me"), "Dyski": Path("/Volumes")}


@pytest.mark.parametrize(
    ("pasted", "expected"),
    [
        ("/Users/me/Desktop/Sesja", "Mac/Desktop/Sesja"),
        ("'/Users/me/Desktop/Sesja ślub'", "Mac/Desktop/Sesja ślub"),  # Finder quotes spaces
        ('"/Users/me/Desktop/Sesja"', "Mac/Desktop/Sesja"),
        ("  /Users/me/Desktop/Sesja/  \n", "Mac/Desktop/Sesja"),
        ("~/Desktop/x", "Mac/Desktop/x"),
        ("/Volumes/SSD/2026/Wesele", "Dyski/SSD/2026/Wesele"),
        ("/Users/me", "Mac"),
        ("/Users/me/a/../b", "Mac/b"),
        (unicodedata.normalize("NFD", "/Users/me/Łódź"), "Mac/Łódź"),
    ],
)
def test_from_host(pasted: str, expected: str) -> None:
    assert from_host(pasted, ROOTS) == expected


@pytest.mark.parametrize(
    "pasted",
    [
        "/etc",
        "/Users/meme/x",
        "/Users/me/../other",
        "Desktop/Sesja",
        "",
        "  ",
        "~other/x",
        "/Users/me/a\x00b",
        "/Users/me/" + "x" * 5000,
    ],  # fmt: skip
)
def test_from_host_refuses_paths_outside(pasted: str) -> None:
    with pytest.raises(InvalidJobPath):
        from_host(pasted, ROOTS)


def test_from_host_prefers_the_deepest_root() -> None:
    roots = {"Mac": Path("/Users/me"), "Zdjecia": Path("/Users/me/Pictures")}
    assert from_host("/Users/me/Pictures/a", roots) == "Zdjecia/a"
