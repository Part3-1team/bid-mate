"""검색하지 않고 직전 답변만 근거로 답합니다. 요약이나 쉬운 설명 요청에 씁니다."""

import re
import time
from typing import Any

from langchain_core.language_models import BaseChatModel

from bid_mate.generation.openai import _create_llm, load_prompt

PROMPT = "previous_v1"
# 이번 답변에는 문서 목록이 없으므로 [2]·[3], 【2】 같은 근거 번호를 지웁니다.
NUMBERS = r"\d+(?:\s*,\s*\d+)*"
CITATION = re.compile(rf"[ \t,·]*(?:\[{NUMBERS}\]|【{NUMBERS}】)")


def answer_from_previous(
    question: str,
    previous_answer: str,
    generation: dict[str, Any],
    llm: BaseChatModel | None = None,
) -> dict[str, Any]:
    """`generate_answer`와 같은 형식으로 답변, 출처, 토큰 사용량, 시간을 반환합니다."""
    messages = load_prompt(PROMPT).format_messages(
        context=CITATION.sub("", previous_answer), question=question
    )
    if llm is None:
        llm = _create_llm(generation)

    started = time.perf_counter()
    response = llm.invoke(messages)
    elapsed = time.perf_counter() - started
    answer = str(response.text).strip()
    if not answer:
        raise ValueError("모델이 빈 답변을 반환했습니다.")
    return {
        "answer": answer,
        "sources": [],
        "usage": dict(getattr(response, "usage_metadata", None) or {}),
        "seconds": round(elapsed, 2),
    }
