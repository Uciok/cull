import xml.etree.ElementTree as ET
from pathlib import Path

from cull.config import XmpStyle
from cull.models import Decision, Label
from cull.xmp import NS_CULL, WriteStatus, render_xmp, sidecar_path, write_xmp

NS_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
NS_XMP = "http://ns.adobe.com/xap/1.0/"


def _desc(xml: str) -> ET.Element:
    root = ET.fromstring(xml.split("?>", 1)[1].rsplit("<?xpacket", 1)[0])
    desc = root.find(f".//{{{NS_RDF}}}Description")
    assert desc is not None
    return desc


def test_render_keep_has_red_label_and_rating() -> None:
    desc = _desc(render_xmp(XmpStyle("Red", 3), Decision(Label.KEEP, ("ok",))))
    assert desc.get(f"{{{NS_XMP}}}Rating") == "3"
    assert desc.get(f"{{{NS_XMP}}}Label") == "Red"
    assert desc.get(f"{{{NS_CULL}}}Decision") == "keep"


def test_render_reject_has_no_label_and_lists_reasons() -> None:
    reasons = ("sharpness 12.3 < 40.0", "series: best is <A&B>")
    desc = _desc(render_xmp(XmpStyle(None, 1), Decision(Label.REJECT, reasons)))
    assert desc.get(f"{{{NS_XMP}}}Label") is None
    items = [li.text for li in desc.iter(f"{{{NS_RDF}}}li")]
    assert items == list(reasons)


def test_write_never_overwrites(tmp_path: Path) -> None:
    target = tmp_path / "DSC01234.xmp"
    target.write_text("lightroom data")
    assert write_xmp(target, "<new/>") is WriteStatus.SKIPPED_EXISTS
    assert target.read_text() == "lightroom data"


def test_write_creates_parent_dirs(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b" / "x.xmp"
    assert write_xmp(target, "<x/>") is WriteStatus.WRITTEN
    assert target.read_text() == "<x/>"


def test_sidecar_path_next_to_photo() -> None:
    assert sidecar_path(Path("/ev/sub/DSC1.ARW"), Path("/ev"), None) == Path("/ev/sub/DSC1.xmp")


def test_sidecar_path_mirrors_tree() -> None:
    got = sidecar_path(Path("/ev/sub/DSC1.ARW"), Path("/ev"), Path("/out"))
    assert got == Path("/out/xmp/sub/DSC1.xmp")


def test_write_overwrites_when_allowed(tmp_path: Path) -> None:
    target = tmp_path / "x.xmp"
    target.write_text("old")
    assert write_xmp(target, "new", overwrite=True) is WriteStatus.WRITTEN
    assert target.read_text() == "new"
