"""ZIP 안의 HWP·PDF를 읽어 페이지 단위 문서 목록으로 만듭니다."""

import io
import logging
import shutil
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

from langchain_community.document_loaders import PyPDFLoader
from pypdf import PdfReader

logger = logging.getLogger(__name__)

SUPPORTED_SUFFIXES = {".hwp", ".pdf"}


def parse_documents(config: dict[str, Any]) -> list[dict[str, Any]]:
    """설정의 ZIP에서 문서를 읽어 document_id, text, metadata 목록을 반환합니다."""
    data = config["data"]
    with tempfile.TemporaryDirectory(prefix="bid_mate_raw_") as temp_dir:
        paths = _extract_files(
            data["zip_path"], data.get("selected_files") or [], Path(temp_dir)
        )
        documents = []
        for path in paths:
            if path.suffix.lower() == ".pdf":
                documents.extend(_load_pdf(path))
            else:
                documents.extend(_load_hwp(path))

    if not documents:
        raise ValueError("문서에서 텍스트를 추출하지 못했습니다.")
    return documents


def _normalize(name: str) -> str:
    """Mac과 다른 운영체제의 한글 파일명 차이를 맞춥니다."""
    return unicodedata.normalize("NFC", name)


def _extract_files(
    zip_path: Path, selected_files: list[str], target_dir: Path
) -> list[Path]:
    """ZIP에서 대상 파일만 꺼내 경로 목록을 반환합니다."""
    if not zip_path.is_file():
        raise FileNotFoundError(f"ZIP 파일을 찾을 수 없습니다: {zip_path.name}")

    selected = {_normalize(name) for name in selected_files}
    found: dict[str, Path] = {}

    with zipfile.ZipFile(zip_path) as archive:
        for item in archive.infolist():
            member = Path(item.filename)
            name = _normalize(member.name)
            if (
                item.is_dir()
                or name.startswith(".")
                or "__MACOSX" in member.parts
                or member.suffix.lower() not in SUPPORTED_SUFFIXES
                or (selected and name not in selected)
            ):
                continue
            if name in found:
                raise ValueError(f"ZIP 안에 같은 파일명이 있습니다: {name}")

            destination = target_dir / member.name
            with archive.open(item) as source, destination.open("wb") as output:
                shutil.copyfileobj(source, output)
            found[name] = destination

    missing = selected - found.keys()
    if missing:
        raise FileNotFoundError(f"ZIP에서 찾지 못한 파일: {', '.join(sorted(missing))}")
    if not found:
        raise ValueError("ZIP 안에 HWP 또는 PDF 파일이 없습니다.")
    return sorted(found.values())


def _make_document(path: Path, page: int, text: str) -> dict[str, Any]:
    name = _normalize(path.name)
    return {
        "document_id": name,
        "text": text,
        "metadata": {"source": name, "page": page},
    }


def _load_pdf(path: Path) -> list[dict[str, Any]]:
    pages = PyPDFLoader(str(path)).load()
    return [
        _make_document(path, page.metadata["page"], page.page_content) for page in pages
    ]


def _load_hwp(path: Path) -> list[dict[str, Any]]:
    """HWP를 PDF로 변환해 읽습니다. page는 변환한 PDF 기준입니다."""
    # rhwp-python의 Linux 휠은 import 단계에서 실패할 수 있습니다(번들 freetype 문제).
    # HWP를 읽지 않는 실행(PDF 파싱, 저장된 인덱스 재사용, 테스트)이 막히지 않도록
    # HWP를 실제로 읽을 때만 불러옵니다.
    try:
        import rhwp
    except ImportError as error:
        raise RuntimeError(
            f"rhwp를 불러오지 못해 HWP를 읽을 수 없습니다: {path.name}. "
            "Linux/WSL에서는 rhwp-python 휠의 freetype 호환성 문제일 수 있습니다. "
            f"원인: {error}"
        ) from error
    reader = PdfReader(io.BytesIO(rhwp.parse(str(path)).render_pdf()))
    documents = []
    for index, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        if not text.strip():
            logger.warning("텍스트 없음: %s %d쪽", path.name, index + 1)
            continue
        documents.append(_make_document(path, index, text))
    return documents
