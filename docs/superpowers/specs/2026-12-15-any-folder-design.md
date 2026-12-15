# Any folder: the whole home folder and external disks, plus a pasted path

Status: approved by user in conversation · 2026-12-15

## Intent
The photographer wanted a system folder dialog. A browser cannot give cull the path of a chosen
folder: it hands over the files themselves, so a session of ARW files would have to be copied
into cull first. Approved instead:
- cull sees the whole home folder and connected disks, still read-only, with writes only when
  XMP is exported;
- a "Wklej ścieżkę" field for a path copied in Finder (Option + right click, "Copy as
  pathname");
- recently used folders on top. The existing "Ostatnie analizy" list already does this.

## Approaches
1. **Wider read-only mounts + pasted path (chosen).** No copying, nothing new to install. The
   cost is a wider area that cull can read.
2. Native dialog in the browser plus upload. It copies whole sessions (tens of GB) and doubles
   disk use. Rejected.
3. A helper app on the Mac with a real Finder dialog. It needs a second program that is always
   running, and it could still only choose folders that cull sees. Rejected.

## Our calls
- **Compose mounts** under one root, each as a named top-level folder:
  - `/photos/Mac` = `$HOME` and `/photos/Dyski` = `/Volumes`, both read-only;
  - the same two under `/export`, writable, used only by the create-only XMP export (ADR 0008);
  - `PHOTOS_DIR` is no longer needed by compose. The k3s demo keeps its own single mount.
- **Folder list:** at the top it shows "Mac" and "Dyski". Symlinked folders are not listed:
  `/Volumes/Macintosh HD` points at the whole disk.
- **Pasted path:** `CULL_HOST_ROOTS=Mac=<home>;Dyski=/Volumes` lets the api turn
  `/Users/<me>/Desktop/Sesja` into `Mac/Desktop/Sesja`.
  - A path outside these roots gets a clear message.
  - A folder that does not exist gets "nie ma takiego folderu".
  - Quotes and a trailing slash, as Finder copies them, are accepted.
  - Pasting opens the folder in the list, ready to analyse.
- **Existing data:** jobs, photos, decisions and descriptions store paths relative to the old
  root (the Desktop). A one-time command adds the prefix `Mac/Desktop` to every stored path. It is
  run after a database backup.
- **Disks plugged in later** must be visible without restarting. This is checked live.
