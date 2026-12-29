"""이미지 등장별 후보와 읽기 전용 데이터 검증을 확인합니다."""

import base64
import hashlib
import io
import sqlite3
from types import SimpleNamespace

import pytest
from PIL import Image, PngImagePlugin

from bid_mate.preprocessing import image_page_probe as probe
from bid_mate.preprocessing.store import save_document


def png_bytes(*, comment: str = "") -> bytes:
    image = Image.new("RGB", (2, 2), "red")
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("comment", comment)
    with io.BytesIO() as buffer:
        image.save(buffer, format="PNG", pnginfo=metadata)
        return buffer.getvalue()


def svg_image(data: bytes) -> str:
    encoded = base64.b64encode(data).decode("ascii")
    return f'<image href="data:image/png;base64,{encoded}" />'


def test_match_images_preserves_repeated_occurrences_and_ambiguity():
    content = png_bytes()
    assets = [{"name": "a.png", "data": content}, {"name": "b.png", "data": content}]
    svg = f'<svg xmlns="http://www.w3.org/2000/svg">{svg_image(content)}{svg_image(content)}</svg>'

    result = probe.match_svg_images(svg, 3, assets)

    assert [row["image_number"] for row in result] == [1, 2]
    assert all(row["page"] == 3 and row["status"] == "다중 후보" for row in result)
    assert all(row["candidates"] == ["a.png", "b.png"] for row in result)


def test_match_pixels_and_mark_unmatched_without_fetching_external_reference():
    first, second = png_bytes(comment="first"), png_bytes(comment="second")
    assert first != second
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg">'
        + svg_image(second)
        + '<image href="https://example.invalid/image.png" />'
        + '<image href="data:image/svg+xml;base64,PHN2Zy8+" />'
        + "</svg>"
    )

    rows = probe.match_svg_images(svg, 1, [{"name": "a.png", "data": first}])

    assert rows[0]["status"] == "단일 후보" and rows[0]["method"] == "픽셀 해시"
    assert (
        rows[1]["status"] == "미연결" and rows[1]["reason"] == "내장 base64 이미지 아님"
    )
    assert rows[2]["status"] == "미연결" and rows[2]["rendered_mime"] == "image/svg+xml"


def test_database_asset_hash_is_checked(tmp_path):
    path = tmp_path / "sample.sqlite"
    data = png_bytes()
    info = {
        "document_id": "sample.hwp",
        "source_sha256": "source",
        "parser": "test",
        "parser_version": "1",
        "settings": {},
        "status": "success",
        "message": "",
    }
    parsed = {
        "units": [],
        "images": [
            {
                "name": "a.png",
                "mime_type": "image/png",
                "sha256": hashlib.sha256(data).hexdigest(),
                "data": data,
            }
        ],
    }
    save_document(path, info, parsed)
    assert probe.load_image_assets(path, "sample.hwp")[0]["data"] == data
    with sqlite3.connect(path) as db:
        db.execute("UPDATE images SET sha256 = 'incorrect'")
    with pytest.raises(ValueError, match="해시"):
        probe.load_image_assets(path, "sample.hwp")


def test_probe_checks_page_bounds_and_reports_page_errors(monkeypatch):
    class FakeDocument:
        page_count = 2

        def to_ir(self):
            return None

        def render_svg(self, index):
            if index == 1:
                raise ValueError("bad page")
            return '<svg xmlns="http://www.w3.org/2000/svg" />'

    document_class = SimpleNamespace(from_bytes=lambda *args, **kwargs: FakeDocument())
    monkeypatch.setitem(
        __import__("sys").modules, "rhwp", SimpleNamespace(Document=document_class)
    )
    monkeypatch.setattr(probe, "_load_native", lambda: None)

    result = probe.probe_hwp_pages(b"data", "sample.hwp", [], [1, 2])
    assert result["requested_pages"] == 2
    assert result["requested_page_numbers"] == [1, 2]
    assert result["failed_pages"] == [{"page": 2, "error_type": "ValueError"}]
    with pytest.raises(ValueError, match="페이지"):
        probe.probe_hwp_pages(b"data", "sample.hwp", [], [1, 1])
