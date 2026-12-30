"""후속 질문을 앞 질문 없이도 이해되는 검색용 질문으로 다시 씁니다(R5).

"그 사업의 하자보수는?"처럼 사업명이 빠진 질문은 그대로 검색하면 근거를 찾기 어렵습니다.
앞 질문만 참고하고 앞 답변은 쓰지 않으므로, 검색 단독 평가와 생성까지 하는 평가의
검색 질문을 같은 방법으로 만듭니다.
"""

import time
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from bid_mate.generation.cost import estimate_cost
from bid_mate.generation.openai import _create_llm

SYSTEM_PROMPT = """\
당신은 공공사업 제안요청서 검색에 쓸 질문을 다듬습니다.
앞 질문을 참고해, 후속 질문을 그것만 읽어도 이해되는 질문 한 문장으로 다시 쓰세요.

- 후속 질문이 가리키는 사업명과 기관명은 앞 질문에 적힌 글자 그대로 넣으세요.
- 후속 질문이 묻는 항목은 빠뜨리지 말고 모두 남기세요.
- 앞 질문에서만 묻던 항목은 넣지 마세요.
- 두 질문에 없는 내용을 더하거나 질문에 답하지 마세요.
- 다시 쓴 질문만 출력하세요."""

# 생성 실험에서 추론 강도 등을 바꿔도 검색 질문이 달라지지 않도록 고정합니다.
REWRITE_OPTIONS = {
    "reasoning_effort": "none",
    "temperature": 0,
    "seed": 42,
    "max_tokens": 300,
}
MODEL_KEYS = ("provider", "model", "base_url", "enable_thinking")


def rewrite_question(
    question: str,
    previous_question: str,
    generation: dict[str, Any],
    llm: BaseChatModel | None = None,
) -> dict[str, Any]:
    """다시 쓴 질문과 걸린 시간, 토큰, 비용을 반환합니다.

    모델은 `generation` 설정의 것을 씁니다. 모델이 빈 글을 돌려주면 기존 방식대로
    두 질문을 이어 붙이고 `fallback`을 True로 남깁니다.
    """
    settings = {key: generation[key] for key in MODEL_KEYS if key in generation}
    if llm is None:
        llm = _create_llm({**settings, **REWRITE_OPTIONS})

    started = time.perf_counter()
    response = llm.invoke(
        [
            SystemMessage(SYSTEM_PROMPT),
            HumanMessage(f"앞 질문: {previous_question}\n후속 질문: {question}"),
        ]
    )
    elapsed = time.perf_counter() - started

    query = " ".join(str(response.text).split())
    usage = dict(getattr(response, "usage_metadata", None) or {})
    return {
        "query": query or f"{previous_question} {question}",
        "fallback": not query,
        "seconds": round(elapsed, 4),
        "usage": usage,
        "cost_usd": estimate_cost(usage, settings),
    }
