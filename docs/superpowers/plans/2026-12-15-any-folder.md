# Any folder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Analyse any folder in the home folder or on a connected disk, and open one by pasting
its path.

**Architecture:** Two named read-only mounts under `/photos` (plus writable twins under
`/export`). A host-root map in settings turns a pasted Mac path into a path under `/photos`. A
one-time relocation prefixes stored paths.

**Spec:** `docs/superpowers/specs/2026-12-15-any-folder-design.md`

## Global Constraints
- Read-only everywhere except the create-only XMP export.
- No path may escape the roots, and symlinks are never followed out of them.
- TDD. Conventional Commits with the Co-Authored-By trailer.

## Review Focus
1. Pasted paths with quotes, a trailing slash, `~`, NFD Polish letters, `..` or a symlink: open
   the right folder or give a clear error, never escape (Task 2).
2. The relocation run twice: it must not double the prefix (Task 3).
3. A disk unplugged while listed or analysed: a clear error, not a crash (Task 1, plus a live
   check).

---

### Task 1: Settings and the folder list
- `Settings.host_roots: dict[str, Path]` from `CULL_HOST_ROOTS` (`Name=/abs/path;…`). The
  default is empty, which turns pasting off (k3s).
- `list_folders` skips symlinked subfolders.
- Tests:
  - `test_host_roots_parsed` and `test_bad_host_roots_fail` (missing `=`, a relative path, a
    duplicate name);
  - `test_symlinked_folders_are_not_listed`.

### Task 2: Pasted path
- `GET /folders/resolve?host_path=` → `{"path": "Mac/Desktop/Sesja"}`. It returns 400 outside the
  roots, 404 when the folder is missing, and 409 when pasting is off.
- Pure function `cull.paths.from_host(host_path, roots) -> str`:
  - strips quotes and whitespace;
  - expands a leading `~` to the root named `Mac`;
  - normalises the path, refusing `..` that leaves a root;
  - converts the result to NFC.
- The route then checks existence with `resolve_job_path`, which already refuses symlink
  escapes.
- Tests:
  - parametrized `from_host` cases: a Finder copy with quotes, a trailing `/`, `~/Desktop/x`,
    NFD input, `/Volumes/SSD/a`, `/etc`, `/Users/me/../other`;
  - route tests for each status.
- UI: a "Wklej ścieżkę" field above the list. Enter resolves the path and opens the folder. The
  error is shown under the field, and digit keys are not captured. Covered by a test.

### Task 3: Relocate stored paths
- `python -m cull.relocate --prefix Mac/Desktop [--dry-run]` updates `jobs.path`,
  `photos.photo_path`, `overrides.photo_path` and `descriptions.photo_path` in one transaction.
  Rows already under the prefix are skipped. It prints the counts.
- `make relocate PREFIX=…` runs it in the api container.
- Tests (Postgres): everything is prefixed, a second run changes nothing, and dry-run writes
  nothing.

### Task 4: Compose, docs, live check
- Compose: mount `${HOME}:/photos/Mac:ro`, `/Volumes:/photos/Dyski:ro` and the writable twins on
  the api. Set `CULL_HOST_ROOTS` in the shared env. Drop `PHOTOS_DIR` from compose and from
  `.env.example`. Update the README.
- **Live**, with the user's approval of the database backup and relocation:
  1. `pg_dump` to `out/`;
  2. `make relocate PREFIX=Mac/Desktop`;
  3. `make up`;
  4. paste a Desktop path and analyse it on a copy;
  5. old analyses still open and export to the right place;
  6. a USB stick or disk image plugged in after start shows under "Dyski" (use a `.dmg`).
