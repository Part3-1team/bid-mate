"""HWP를 rhwp(본문·표)와 olefile(이미지)로 읽습니다."""

import ctypes
import hashlib
import html
import io
import re
import sys
import zlib
from collections import defaultdict
from importlib.metadata import version
from typing import Any

import olefile
from PIL import Image

PARSER_NAME = "rhwp+olefile"
SETTINGS = {
    "text_format": "markdown",
    "unit": "section",
    "supplement_missing": True,
}


def parser_version() -> str:
    return f"rhwp-python {version('rhwp-python')}, olefile {version('olefile')}"


def _load_native() -> None:
    if sys.platform.startswith("linux"):
        # Linux 휠에 빠진 FreeType 심볼을 시스템 라이브러리에서 가져옵니다.
        ctypes.CDLL("libfreetype.so.6", mode=ctypes.RTLD_GLOBAL)


def _key(text: str) -> str:
    """표기 차이를 무시하고 비교하도록 글자와 숫자만 남깁니다."""
    return re.sub(r"[\W_]+", "", html.unescape(text))


def section_markdown(part: Any) -> str:
    """Markdown 변환에서 빠진 셀 안의 표와 문단을 뒤에 덧붙입니다.

    rhwp는 병합 셀이 없는 표를 바꿀 때 셀 안의 표를 건너뜁니다.
    """
    text = part.to_markdown()
    found = _key(text)
    extras = []
    for block in part.iter_blocks(scope="body", recurse=True):
        if block.kind == "table":
            cell_texts = [
                getattr(child, "text", "")
                for cell in block.cells
                for child in cell.blocks
                if child.kind in ("paragraph", "list_item")
            ]
            if all(_key(t) in found for t in cell_texts):
                continue
            extra = part.model_copy(update={"body": [block]}).to_markdown()
        elif block.kind in ("paragraph", "list_item"):
            if _key(block.text) in found:
                continue
            extra = block.text
        else:
            continue
        extras.append(extra.strip())
        found += _key(extra)
    if not extras:
        return text
    return "\n\n".join([text.rstrip(), *extras]) + "\n"


def parse_hwp(data: bytes, name: str) -> dict[str, Any]:
    """섹션별 본문, 이미지, 경고를 반환합니다."""
    _load_native()
    from rhwp import Document

    ir = Document.from_bytes(data, source_uri=name).to_ir()
    sections = defaultdict(list)
    for block in ir.body:
        sections[block.prov.section_idx + 1].append(block)

    units = []
    for number, blocks in sorted(sections.items()):
        part = ir.model_copy(update={"body": blocks, "furniture": type(ir.furniture)()})
        text = section_markdown(part)
        if text.strip():
            units.append({"location_type": "section", "location": number, "text": text})

    images, warnings = _extract_images(data)
    return {"units": units, "images": images, "warnings": warnings}


def _extract_images(data: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    """BinData에서 열 수 있는 이미지만 꺼냅니다. 나머지는 경고로 남깁니다."""
    images, warnings = [], []
    with olefile.OleFileIO(io.BytesIO(data)) as source:
        for path in source.listdir():
            if path[0] != "BinData":
                continue
            content = source.openstream(path).read()
            try:
                content = zlib.decompress(content, -15)
            except zlib.error:
                pass  # 압축하지 않고 저장한 항목입니다.
            try:
                with Image.open(io.BytesIO(content)) as image:
                    mime_type = Image.MIME.get(image.format, "application/octet-stream")
                    image.verify()
            except Exception as error:  # noqa: BLE001 - 형식마다 예외가 다름
                warnings.append(
                    f"이미지로 읽지 못함: {path[-1]} ({type(error).__name__})"
                )
                continue
            images.append(
                {
                    "name": path[-1],
                    "mime_type": mime_type,
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "data": content,
                }
            )
    return images, warnings
