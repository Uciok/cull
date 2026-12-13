"""infra/vm.sh decides which photos the k3s demo VM mounts. `limactl` and `uv` are faked."""

import os
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FAKE_LIMACTL = """#!/usr/bin/env bash
if [ "$1" = list ]; then
  if [ -z "${FAKE_VM_PHOTOS:-}" ]; then exit 0; fi
  case "$*" in *--format*) printf '%s\\n' "$FAKE_VM_PHOTOS" ;; *) echo cull ;; esac
  exit 0
fi
printf '%s\\n' "$@" > "$FAKE_LOG"
"""


def _run(tmp_path: Path, **env: str) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name, body in {"limactl": FAKE_LIMACTL, "uv": "#!/usr/bin/env bash\nexit 0\n"}.items():
        f = bin_dir / name
        f.write_text(body)
        f.chmod(f.stat().st_mode | stat.S_IXUSR)
    log = tmp_path / "limactl.log"
    base = {k: v for k, v in os.environ.items() if k != "PHOTOS_DIR"}
    full = {**base, "PATH": f"{bin_dir}:{os.environ['PATH']}", "FAKE_LOG": str(log), **env}
    proc = subprocess.run(
        [str(ROOT / "infra" / "vm.sh")], env=full, cwd=tmp_path, capture_output=True, text=True
    )
    return proc, log.read_text().splitlines() if log.exists() else []


def test_default_is_the_demo_set(tmp_path: Path) -> None:
    proc, args = _run(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert f"--param=photos={ROOT}/out/demo-photos" in args


@pytest.mark.parametrize("name", ["Budapeszt ślub", "Cash$Money", "a`id -un`b", 'say "cheese"'])
def test_own_folder_is_passed_literally(tmp_path: Path, name: str) -> None:
    folder = tmp_path / name
    folder.mkdir()
    proc, args = _run(tmp_path, PHOTOS_DIR=str(folder))
    assert proc.returncode == 0, proc.stderr
    assert f"--param=photos={folder}" in args


def test_relative_folder_becomes_absolute(tmp_path: Path) -> None:
    (tmp_path / "shoot").mkdir()
    proc, args = _run(tmp_path, PHOTOS_DIR="shoot")
    assert proc.returncode == 0, proc.stderr
    assert f"--param=photos={tmp_path / 'shoot'}" in args


def test_missing_folder_fails_and_is_not_created(tmp_path: Path) -> None:
    proc, args = _run(tmp_path, PHOTOS_DIR=str(tmp_path / "typo"))
    assert proc.returncode != 0 and "not a folder" in proc.stderr
    assert args == [] and not (tmp_path / "typo").exists()


def test_existing_vm_with_other_photos_fails(tmp_path: Path) -> None:
    proc, args = _run(tmp_path, FAKE_VM_PHOTOS="/Users/me/private shoot")
    assert proc.returncode != 0 and "make k8s-down" in proc.stderr
    assert args == []


def test_existing_vm_with_same_photos_is_started(tmp_path: Path) -> None:
    proc, args = _run(tmp_path, FAKE_VM_PHOTOS=f"{ROOT}/out/demo-photos")
    assert proc.returncode == 0, proc.stderr
    assert args[0] == "start" and args[-1] == "cull"
