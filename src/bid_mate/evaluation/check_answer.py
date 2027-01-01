"""답변의 숫자와 인용 번호를 규칙으로 검사합니다. API를 호출하지 않습니다."""

import re
from typing import Any

from bid_mate.generation.citations import (
    cited_numbers,
    is_fixed_refusal,
    strip_citations,
)
from bid_mate.generation.context import dedup_hits


def numbers_in(text: str) -> set[str]:
    """두 자리 이상 숫자를 쉼표를 빼고 모읍니다."""
    return {number.replace(",", "") for number in re.findall(r"\d[\d,]*\d", text)}


def check_answer(
    result: dict[str, Any],
    hits: list[dict[str, Any]] | list[str],
    context_format: str = "v1",
) -> dict[str, Any]:
    """답변의 숫자가 검색 결과에 있는지, 인용 번호가 맞는지 확인합니다.

    `context_format`은 답변을 만들 때 쓴 값이어야 번호 범위가 맞습니다.
    '1억 5천만 원'처럼 문서와 표기가 다르면 근거가 있어도 숫자 오류로 셉니다.
    """
    # 저장된 contexts는 문자열 목록이며, 기존 호출의 검색 hit 형식도 지원한다.
    context_hits = [{"text": hit} if isinstance(hit, str) else hit for hit in hits]
    if context_format == "doc_block":
        context_hits = dedup_hits(context_hits)
    answer = result["answer"]
    supported = set().union(*(numbers_in(hit["text"]) for hit in context_hits))
    unsupported = sorted(numbers_in(strip_citations(answer)) - supported)
    cited = cited_numbers(answer)
    bad_citations = [number for number in cited if not 1 <= number <= len(context_hits)]
    has_citation = bool(cited) or is_fixed_refusal(answer)
    return {
        "unsupported_numbers": unsupported,
        "has_citation": has_citation,
        "bad_citations": bad_citations,
        "verify_ok": has_citation and not unsupported and not bad_citations,
    }
