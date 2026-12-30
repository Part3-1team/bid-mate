"""답변의 [번호] 인용을 출처로 바꾸고 답변 글을 정리합니다."""

import re
from collections.abc import Iterable
from typing import Any

from bid_mate.generation.context import source_label
from bid_mate.generation.few_shot import REFUSAL

# [1]과 [1, 2] 형식을 모두 읽습니다.
CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def cited_numbers(answer: str) -> list[int]:
    """답변에 적힌 [번호]를 나온 순서대로 읽습니다."""
    return [
        int(number) for group in CITATION.findall(answer) for number in group.split(",")
    ]


def strip_citations(answer: str) -> str:
    """답변에서 [번호] 표시를 지웁니다."""
    return re.sub(rf"\s*{CITATION.pattern}", "", answer)


def is_fixed_refusal(answer: str) -> bool:
    """답변 전체가 고정 거절 문구인지 확인합니다."""
    return strip_citations(answer).strip(" .") == REFUSAL


def postprocess_answer(answer: str) -> str:
    """마크다운 굵게(**, __)와 제목(#) 기호를 지우고 앞뒤 공백을 정리합니다."""
    answer = re.sub(r"\*\*|__", "", answer)
    answer = re.sub(r"^\s*#+\s*", "", answer, flags=re.MULTILINE)
    return answer.strip()


def build_citations(
    hits: list[dict[str, Any]],
    answer: str | None = None,
    numbers: Iterable[int] | None = None,
) -> list[dict[str, Any]]:
    """인용한 청크를 `n`, `document_id`, `chunk_id`, `label`로 반환합니다.

    `numbers`가 있으면 그 번호를, 없으면 `answer`에 적힌 [번호]를 씁니다. 둘 다
    없으면 hits 전체입니다. hits에 없는 번호는 뺍니다. hits는 `build_context`에
    넘긴 것과 같은 목록이어야 번호가 맞습니다.
    """
    if numbers is None:
        numbers = range(1, len(hits) + 1) if answer is None else cited_numbers(answer)
    return [
        {
            "n": number,
            "document_id": hits[number - 1]["document_id"],
            "chunk_id": hits[number - 1].get("chunk_id"),
            "label": source_label(hits[number - 1]),
        }
        for number in sorted(set(numbers))
        if 1 <= number <= len(hits)
    ]
