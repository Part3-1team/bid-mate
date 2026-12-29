"""실험용: HWP 렌더링 페이지와 저장된 이미지 후보를 내용으로 대조합니다.

페이지는 rhwp 렌더링 기준이며 본문 삽입 위치나 원본 뷰어 페이지를 보장하지 않습니다.
"""

import base64
import binascii
import hashlib
import io
import sqlite3
import xml.etree.ElementTree as ET
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from typing import Any

from PIL import Image

from bid_mate.preprocessing.hwp import _load_native
from bid_mate.preprocessing.repair import repair_style_names


def load_image_assets(db_path: Path, document_id: str) -> list[dict[str, Any]]:
    """기존 DB의 이미지 바이트를 읽고 저장된 해시를 검증합니다."""
    uri = db_path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        rows = db.execute(
            "SELECT name, mime_type, sha256, data FROM images "
            "WHERE document_id = ? ORDER BY name",
            (document_id,),
        ).fetchall()
    assets = []
    for name, mime, digest, data in rows:
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("저장 이미지와 기록된 해시가 다릅니다.")
        assets.append({"name": name, "mime_type": mime, "data": data})
    return assets


def image_fingerprints(data: bytes) -> tuple[str, tuple[int, int, str] | None]:
    """원본 바이트 해시와 읽을 수 있는 경우 RGBA 픽셀 해시를 반환합니다."""
    digest = hashlib.sha256(data).hexdigest()
    pixels = None
    try:
        with Image.open(io.BytesIO(data)) as image:
            rgba = image.convert("RGBA")
            pixels = (
                rgba.width,
                rgba.height,
                hashlib.sha256(rgba.tobytes()).hexdigest(),
            )
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        pass  # 바이트만 비교하며 표시 가능 여부를 단정하지 않습니다.
    return digest, pixels


def match_svg_images(
    svg: str | bytes, page_number: int, assets: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """한 렌더링 페이지의 이미지 등장별 후보를 반환합니다."""
    candidates = [
        (asset["name"], *image_fingerprints(asset["data"])) for asset in assets
    ]
    return _match_svg_images(svg, page_number, candidates)


def _match_svg_images(
    svg: str | bytes,
    page_number: int,
    candidates: list[tuple[str, str, tuple[int, int, str] | None]],
) -> list[dict[str, Any]]:
    """이미 계산한 원본 지문으로 페이지를 비교합니다."""
    root = ET.fromstring(svg)
    result = []
    for item in root.iter():
        if item.tag.rsplit("}", 1)[-1] != "image":
            continue
        href = item.get("href") or item.get("{http://www.w3.org/1999/xlink}href") or ""
        mime = (
            href.split(";", 1)[0].removeprefix("data:")
            if href.startswith("data:")
            else None
        )
        matches: list[str] = []
        method = None
        reason = None
        if ";base64," not in href:
            reason = "내장 base64 이미지 아님"
        else:
            try:
                raw = base64.b64decode(href.split(",", 1)[1], validate=True)
            except (ValueError, binascii.Error):
                reason = "이미지 인코딩 오류"
            else:
                digest, pixels = image_fingerprints(raw)
                matches = sorted(name for name, sha, _ in candidates if sha == digest)
                if matches:
                    method = "바이트 해시"
                elif pixels is not None:
                    matches = sorted(name for name, _, px in candidates if px == pixels)
                    if matches:
                        method = "픽셀 해시"
                if not matches:
                    reason = "일치 후보 없음"
        result.append(
            {
                "page": page_number,
                "image_number": len(result) + 1,
                "rendered_mime": mime,
                "status": "단일 후보"
                if len(matches) == 1
                else "다중 후보"
                if matches
                else "미연결",
                "method": method,
                "candidates": matches,
                "reason": reason,
            }
        )
    return result


def probe_hwp_pages(
    data: bytes, name: str, assets: list[dict[str, Any]], pages: list[int] | None = None
) -> dict[str, Any]:
    """선택한 1부터 시작하는 페이지를 렌더링해 이미지 등장 정보를 확인합니다."""
    _load_native()
    from rhwp import Document

    repaired_count = 0
    try:
        document = Document.from_bytes(data, source_uri=name)
        document.to_ir()  # 스타일 이름 오류는 렌더링 전에 확인합니다.
    except ValueError as error:
        if "surrogate" not in str(error):
            raise
        repaired, repaired_count = repair_style_names(data)
        if not repaired_count:
            raise
        document = Document.from_bytes(repaired, source_uri=name)
        document.to_ir()

    total_pages = document.page_count
    selected = list(range(1, total_pages + 1)) if pages is None else pages
    if len(set(selected)) != len(selected) or any(
        isinstance(page, bool)
        or not isinstance(page, int)
        or not 1 <= page <= total_pages
        for page in selected
    ):
        raise ValueError("페이지는 중복 없는 1부터 시작하는 정수여야 합니다.")
    occurrences, failed_pages = [], []
    candidates = [
        (asset["name"], *image_fingerprints(asset["data"])) for asset in assets
    ]
    for page in selected:
        try:
            occurrences.extend(
                _match_svg_images(document.render_svg(page - 1), page, candidates)
            )
        except (ValueError, RuntimeError, OSError, ET.ParseError) as error:
            failed_pages.append({"page": page, "error_type": type(error).__name__})
    return {
        "page_basis": "rhwp SVG 렌더링 기준, 1부터 시작",
        "renderer_version": version("rhwp-python"),
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "total_pages": total_pages,
        "requested_pages": len(selected),
        "requested_page_numbers": sorted(selected),
        "failed_pages": failed_pages,
        "repaired_style_names": repaired_count,
        "asset_count": len(assets),
        "asset_manifest": [
            {"name": asset["name"], "sha256": hashlib.sha256(asset["data"]).hexdigest()}
            for asset in assets
        ],
        "occurrences": occurrences,
    }
