"""검색 결과(hits)를 모델에 넣을 참고 문맥으로 만듭니다."""

from typing import Any

CONTEXT_FORMATS = ("v1", "doc_block")


def dedup_hits(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """본문이 같은 청크는 첫 번째만 남깁니다. 순서는 바꾸지 않습니다.

    문맥 번호와 인용 번호가 어긋나지 않도록 한 번만 부르고, 그 결과를
    `build_context`와 `build_citations`에 똑같이 넘깁니다.
    """
    seen = set()
    unique = []
    for hit in hits:
        text = hit["text"].strip()
        if text not in seen:
            seen.add(text)
            unique.append(hit)
    return unique


def source_label(hit: dict[str, Any]) -> str:
    """파일명과 페이지를 사람이 읽는 출처로 바꿉니다."""
    source = str(hit["metadata"].get("source", "문서명 확인 필요"))
    page = hit["metadata"].get("page")
    section = hit["metadata"].get("section")

    if (
        hit["metadata"].get("location_type") == "section"
        and isinstance(hit["metadata"].get("location"), int)
        and source.lower().endswith(".hwp")
    ):
        location = f"HWP 섹션 {hit['metadata']['location']}"
    elif isinstance(section, int) and source.lower().endswith(".hwp"):
        # 파싱 결과 DB의 HWP는 쪽 대신 구역(1부터) 단위입니다.
        location = f"HWP {section}번째 구역"
    elif isinstance(page, int) and source.lower().endswith(".hwp"):
        location = f"HWP 변환 PDF 기준 {page + 1}쪽"
    elif isinstance(page, int) and source.lower().endswith(".pdf"):
        location = f"PDF 뷰어 {page + 1}쪽"
    else:
        location = "위치 확인 필요"
    return f"{source}, {location}"


def build_context(hits: list[dict[str, Any]], context_format: str = "v1") -> str:
    """hits를 1번부터 번호를 붙인 참고 문맥으로 만듭니다.

    v1은 기존 baseline 형식이고, doc_block은 청크마다 `<doc id="번호">`로 감쌉니다.
    """
    if context_format == "v1":
        return "\n\n".join(
            f"[{number}] 출처: {source_label(hit)}\n{hit['text']}"
            for number, hit in enumerate(hits, 1)
        )
    if context_format == "doc_block":
        return "\n\n".join(
            f'<doc id="{number}">\n'
            f"문서: {hit['document_id']}\n"
            f"출처: {source_label(hit)}\n"
            f"내용:\n{hit['text'].strip()}\n"
            "</doc>"
            for number, hit in enumerate(hits, 1)
        )
    raise ValueError(f"지원하지 않는 context_format: {context_format}")
