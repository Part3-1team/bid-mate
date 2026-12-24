"""PDF를 읽습니다. 임시 파서이며, parse_pdf의 반환 형식만 지키면 교체할 수 있습니다."""

import tempfile
from importlib.metadata import version
from pathlib import Path
from typing import Any

from langchain_community.document_loaders import PyPDFLoader

PARSER_NAME = "PyPDFLoader"
SETTINGS = {"text_format": "plain", "unit": "page", "page_start": 0}


def parser_version() -> str:
    return f"pypdf {version('pypdf')}"


def parse_pdf(data: bytes, name: str) -> dict[str, Any]:
    """페이지별 본문을 반환합니다. 이미지는 아직 꺼내지 않습니다."""
    with tempfile.TemporaryDirectory(prefix="bid_mate_pdf_") as temp_dir:
        path = Path(temp_dir) / "source.pdf"
        path.write_bytes(data)
        pages = PyPDFLoader(str(path)).load()

    units, warnings = [], []
    for page in pages:
        number = page.metadata["page"]
        if page.page_content.strip():
            units.append(
                {"location_type": "page", "location": number, "text": page.page_content}
            )
        else:
            warnings.append(f"텍스트 없음: {number + 1}쪽")
    return {"units": units, "images": [], "warnings": warnings}
