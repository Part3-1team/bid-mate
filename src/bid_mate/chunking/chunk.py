"""설정의 청킹 방식(`chunking.strategy`)대로 청크를 만듭니다.

- `recursive`(기본): 페이지(단위)마다 글자 수 기준 재귀 분할. 기존 베이스라인 `split_documents`
- `heading`: 문서별로 정리한 뒤 장·절 제목 기준 분할 (청킹 실험 C2·NP-C2T)

`chunking.html_tables`가 있으면 자르기 전에 HTML 표를 바꿉니다(`chunking/tables.py`).
"""

from typing import Any

from bid_mate.chunking.heading import split_documents_by_headings
from bid_mate.chunking.split import split_documents
from bid_mate.chunking.tables import convert_html_tables

STRATEGIES = ("recursive", "heading")


def chunk_documents(
    documents: list[dict[str, Any]], config: dict[str, Any]
) -> list[dict[str, Any]]:
    """표 변환 → 청킹 방식대로 분할. 반환 형식은 `split_documents`와 같습니다."""
    chunking = config["chunking"]
    strategy = chunking.get("strategy", "recursive")
    if strategy not in STRATEGIES:
        raise ValueError(f"chunking.strategy는 {STRATEGIES} 중 하나여야 합니다.")
    documents = convert_html_tables(documents, chunking.get("html_tables"))
    if strategy == "heading":
        return split_documents_by_headings(documents, config)
    return split_documents(documents, config)
