"""문서를 정리한 뒤 장·절 제목 기준으로 청크를 만듭니다 (청킹 실험 C2·NP-C2T).

1. 정리: 문서별로 페이지(단위)를 합치고, 쪽 번호 줄(`-4-`)·그림 자리 표시 줄(`![image](...)`)을
   지우고, 줄 끝 공백과 연속 빈 줄을 정리합니다. 청크가 페이지를 넘을 수 있게 됩니다.
2. 제목 기준 분할: 40자 이하이고 '다'로 끝나지 않는 줄 중 로마 숫자(Ⅰ, IV.)로 시작하면 장,
   `1.`처럼 숫자와 점으로 시작하면 절로 봅니다. 짧은 절은 같은 장 안에서 chunk_size까지 붙이고,
   chunk_size를 넘는 절은 재귀 분할합니다. 200자보다 짧은 앞 조각(제목만 남은 경우 등)은 다음 긴 절에 붙입니다.

실험 결과는 「청킹 최종 선정 보고서」를 참고합니다.
"""

import re
from collections import Counter
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter

CHAPTER_RE = re.compile(r"^\s*(?:[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]|[IVX]{1,4})\s*[.\s]\s*[가-힣A-Za-z]")
SECTION_RE = re.compile(r"^\s*\d{1,2}\.\s*[가-힣A-Za-z]")
PAGE_NUMBER_RE = re.compile(r"^\s*-\s*\d+\s*-\s*$")
IMAGE_LINE_RE = re.compile(r"^\s*!\[[^\]]*\]\([^)]*\)\s*$")
HEADING_MAX_CHARS = 40  # 이보다 긴 줄은 본문 문장으로 봅니다
ORPHAN_MAX_CHARS = 200  # 이보다 짧은 앞 조각은 다음 긴 절에 붙입니다


def clean_page(text: str) -> str:
    """쪽 번호 줄과 그림 자리 표시 줄을 지우고, 줄 끝 공백과 연속 빈 줄을 정리합니다."""
    lines = [
        line.rstrip()
        for line in text.splitlines()
        if not PAGE_NUMBER_RE.match(line) and not IMAGE_LINE_RE.match(line)
    ]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def merge_pages(documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """페이지 단위 문서를 문서 하나로 합칩니다. 각 페이지가 시작하는 위치를 기록합니다."""
    merged: dict[str, dict[str, Any]] = {}
    for document in documents:
        item = merged.setdefault(
            document["document_id"],
            {
                "document_id": document["document_id"],
                "text": "",
                "pages": [],
                "metadata": {},
            },
        )
        page_text = clean_page(document["text"])
        if not page_text:
            continue
        if item["text"]:
            item["text"] += "\n\n"
        metadata = document["metadata"]
        # PDF는 page(쪽), 파싱 결과 DB의 HWP는 section(구역) 번호를 씁니다.
        # 출처 표시(`source_label`)가 둘을 구분하므로 키를 그대로 남깁니다.
        key = "page" if "page" in metadata else "section"
        item["pages"].append((len(item["text"]), {key: metadata.get(key)}))
        item["text"] += page_text
        item["metadata"] = {
            "source": document["metadata"].get("source", document["document_id"])
        }
    return list(merged.values())


def heading_level(line: str, levels: int = 2) -> int | None:
    """제목 줄이면 1(장)·2(절), 아니면 None을 반환합니다."""
    text = line.strip()
    # 새 파싱(PDF)은 제목에 # 이나 ** 가 붙어 있습니다.
    text = re.sub(r"^#{1,6}\s*", "", text)
    text = re.sub(r"^\*\*(.+)\*\*$", r"\1", text).strip()
    if not text or len(text) > HEADING_MAX_CHARS or text.endswith(("다.", "다")):
        return None
    if CHAPTER_RE.match(text):
        return 1
    if levels >= 2 and SECTION_RE.match(text):
        return 2
    return None


def split_by_headings(
    text: str,
    splitter: RecursiveCharacterTextSplitter,
    chunk_size: int,
    levels: int = 2,
) -> list[str]:
    """제목 줄에서 나누고, 짧은 절은 장 안에서 chunk_size까지 붙입니다. 긴 절은 재귀 분할합니다."""
    units: list[tuple[int | None, str]] = []
    current: list[str] = []
    current_level = None
    for line in text.split("\n"):
        level = heading_level(line, levels)
        if level is not None and "".join(current).strip():
            units.append((current_level, "\n".join(current).strip()))
            current = []
        if level is not None:
            current_level = level
        current.append(line)
    if "".join(current).strip():
        units.append((current_level, "\n".join(current).strip()))

    chunks: list[str] = []
    buffer = ""
    for level, unit in units:
        if len(unit) > chunk_size:
            # 앞에 쌓인 글이 제목 정도로 짧으면 떼어 내지 않고 긴 절 앞에 붙여서 자릅니다.
            if buffer and len(buffer) < ORPHAN_MAX_CHARS:
                unit = f"{buffer}\n{unit}"  # 빈 줄 없이 붙여야 재귀 분할에서 다시 떨어지지 않습니다
            elif buffer:
                chunks.append(buffer)
            buffer = ""
            chunks.extend(splitter.split_text(unit))
            continue
        if buffer and (level == 1 or len(buffer) + 2 + len(unit) > chunk_size):
            chunks.append(buffer)
            buffer = unit
        else:
            buffer = f"{buffer}\n\n{unit}" if buffer else unit
    if buffer:
        chunks.append(buffer)
    return chunks


def split_documents_by_headings(
    documents: list[dict[str, Any]], config: dict[str, Any]
) -> list[dict[str, Any]]:
    """문서를 정리하고 장·절 제목 기준으로 나눕니다. 반환 형식은 `split_documents`와 같습니다.

    청크 metadata의 page는 청크가 시작하는 페이지 번호입니다. 파싱 결과 DB의 HWP는 page 대신
    section(구역 번호)을 남깁니다.
    """
    chunking = config["chunking"]
    levels = int(chunking.get("heading_levels", 2))
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunking["chunk_size"],
        chunk_overlap=chunking["chunk_overlap"],
    )

    counts: Counter[str] = Counter()
    chunks = []
    for document in merge_pages(documents):
        document_id = document["document_id"]
        texts = split_by_headings(
            document["text"], splitter, chunking["chunk_size"], levels
        )
        cursor = 0
        location: dict[str, Any] = {}
        for text in texts:
            counts[document_id] += 1
            position = document["text"].find(text.split("\n", 1)[0], cursor)
            if position >= 0:
                cursor = position + 1
                starts = [
                    start for offset, start in document["pages"] if offset <= position
                ]
                location = starts[-1] if starts else location
            chunks.append(
                {
                    "chunk_id": f"{document_id}__{counts[document_id]:04d}",
                    "document_id": document_id,
                    "text": text,
                    "metadata": {**document["metadata"], **location},
                }
            )
    return chunks
