"""XMP sidecars readable by Lightroom Classic (Metadata > Read Metadata from Files)."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from cull.config import XmpStyle
from cull.models import Decision

NS_CULL = "http://ns.cull.local/1.0/"


class WriteStatus(StrEnum):
    WRITTEN = "written"
    SKIPPED_EXISTS = "skipped_exists"


def render_xmp(style: XmpStyle, decision: Decision) -> str:
    label_attr = f"\n   xmp:Label={quoteattr(style.label)}" if style.label else ""
    reasons = "\n".join(f"     <rdf:li>{escape(r)}</rdf:li>" for r in decision.reasons)
    return f"""<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
   xmlns:xmp="http://ns.adobe.com/xap/1.0/"
   xmlns:cull="{NS_CULL}"
   xmp:Rating="{style.rating}"{label_attr}
   cull:Decision="{decision.label.value}">
   <cull:Reasons>
    <rdf:Seq>
{reasons}
    </rdf:Seq>
   </cull:Reasons>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>
"""


def write_xmp(
    target: Path, content: str, overwrite: bool = False, create_dirs: bool = True
) -> WriteStatus:
    """Create the sidecar. Without `overwrite`, an existing file (it may hold Lightroom edits)
    is left untouched. `overwrite` and `create_dirs` are only for the tool's own output folder."""
    if create_dirs:
        target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("w" if overwrite else "x", encoding="utf-8") as fh:
            fh.write(content)
    except FileExistsError:
        return WriteStatus.SKIPPED_EXISTS
    return WriteStatus.WRITTEN


def sidecar_path(photo: Path, root: Path, out: Path | None) -> Path:
    """Next to the photo when `out` is None, else mirrored under `out/xmp/`."""
    if out is None:
        return photo.with_suffix(".xmp")
    return out / "xmp" / photo.relative_to(root).with_suffix(".xmp")
