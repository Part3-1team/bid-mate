"""질문에 답하려면 문서 검색이 필요한지 판단합니다(R9).

- `search`: 검색합니다. 애매하거나 판단에 실패해도 검색합니다
- `previous`: 검색하지 않고 직전 답변을 다시 정리합니다(요약, 쉬운 설명)
- `chat`: 검색하지 않고 정해진 문구로 답합니다(인사, 감사)

필요한 검색을 건너뛰면 근거 없이 답할 수 있으므로, 확실할 때만 검색을 생략합니다.
질문 재작성(R5)의 결과가 달라지지 않도록 판단은 따로 호출합니다.
"""

import time
from typing import Any

from langchain_community.vectorstores import FAISS
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from openai import OpenAIError

from bid_mate.generation.cost import estimate_cost
from bid_mate.generation.openai import _create_llm
from bid_mate.generation.small_talk import small_talk_reply
from bid_mate.retrieval.document_match import get_document_matcher
from bid_mate.retrieval.rewrite import MODEL_KEYS, REWRITE_OPTIONS

ACTIONS = ("search", "previous", "chat")
SYSTEM_PROMPT = """\
사용자의 후속 요청을 처리하는 데 문서 검색이 필요한지 판단하세요.
- search: 새로운 정보나 더 자세한 내용이 필요한 요청
- previous: 직전 답변의 내용은 그대로 두고 형태만 바꾸는 요청
- chat: 인사, 감사, 확인처럼 정보를 묻지 않는 말
조금이라도 애매하면 search를 고르세요.
search, previous, chat 중 하나만 출력하세요."""
ROUTE_OPTIONS = {**REWRITE_OPTIONS, "max_tokens": 16}


def route_question(
    question: str,
    history: tuple[str, str] | None,
    store: FAISS,
    config: dict[str, Any],
    llm: BaseChatModel | None = None,
) -> dict[str, Any]:
    """`action`과 판단한 방법(`method`)을 반환합니다.

    첫 질문이거나 사업명·기관명이 있으면 LLM을 호출하지 않고 검색합니다.
    """
    if small_talk_reply(question):
        return {"action": "chat", "method": "rule"}
    if history is None:
        return {"action": "search", "method": "first_question"}
    if get_document_matcher(store).find(question):
        return {"action": "search", "method": "document_name"}
    return _ask_llm(question, history[0], config["generation"], llm)


def _ask_llm(
    question: str,
    previous_question: str,
    generation: dict[str, Any],
    llm: BaseChatModel | None,
) -> dict[str, Any]:
    settings = {key: generation[key] for key in MODEL_KEYS if key in generation}
    if llm is None:
        llm = _create_llm({**settings, **ROUTE_OPTIONS})

    started = time.perf_counter()
    try:
        response = llm.invoke(
            [
                SystemMessage(SYSTEM_PROMPT),
                HumanMessage(f"직전 질문: {previous_question}\n후속 요청: {question}"),
            ]
        )
    except OpenAIError:
        text, usage = "", {}
    else:
        text = str(response.text).strip().lower()
        usage = dict(getattr(response, "usage_metadata", None) or {})
    return {
        "action": text if text in ACTIONS else "search",
        "method": "llm",
        "fallback": text not in ACTIONS,
        "seconds": round(time.perf_counter() - started, 4),
        "usage": usage,
        "cost_usd": estimate_cost(usage, settings),
    }
