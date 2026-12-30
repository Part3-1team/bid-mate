"""후속 질문 재작성(R5) 테스트. 외부 API를 호출하지 않습니다."""

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from bid_mate import pipeline
from bid_mate.config import ROOT, load_config
from bid_mate.retrieval import rewrite
from bid_mate.retrieval.search import get_retrieval_options

GENERATION = {
    "provider": "openai",
    "model": "gpt-6-luna",
    "reasoning_effort": "medium",
    "prompt": "v2",
}
HISTORY = ("가상시 챗봇 사업의 예산은?", "1억 원입니다.")
QUESTION = "그 사업의 하자보수 기간은?"
REWRITTEN = "가상시 챗봇 사업의 하자보수 기간은?"
HITS = [
    {
        "chunk_id": "a-0",
        "document_id": "a.hwp",
        "text": "하자보수 12개월",
        "score": 1.0,
        "metadata": {"source": "a.hwp", "section": 1},
    }
]


def _config(mode=None):
    retrieval = {"top_k": 5}
    if mode:
        retrieval["query_rewrite"] = mode
    return {"retrieval": retrieval, "generation": GENERATION}


def _llm(text):
    usage = {"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100}
    return GenericFakeChatModel(messages=iter([AIMessage(text, usage_metadata=usage)]))


@pytest.fixture
def queries(monkeypatch):
    seen = []

    def fake_retrieve(query, store, config):
        seen.append(query)
        return {"query": query, "hits": HITS}

    monkeypatch.setattr(pipeline, "retrieve_documents", fake_retrieve)
    return seen


def test_rewrite_returns_query_and_cost():
    result = rewrite.rewrite_question(
        QUESTION, HISTORY[0], GENERATION, _llm(f" {REWRITTEN}\n")
    )

    assert result["query"] == REWRITTEN
    assert result["fallback"] is False
    assert result["cost_usd"] == pytest.approx(0.00015)


def test_empty_rewrite_falls_back_to_joined_question():
    result = rewrite.rewrite_question(QUESTION, HISTORY[0], GENERATION, _llm("  "))

    assert result["query"] == pipeline.build_search_query(QUESTION, HISTORY)
    assert result["fallback"] is True


def test_rewrite_model_ignores_generation_experiment_options(monkeypatch):
    created = []

    def fake_create(generation):
        created.append(generation)
        return _llm(REWRITTEN)

    monkeypatch.setattr(rewrite, "_create_llm", fake_create)
    rewrite.rewrite_question(QUESTION, HISTORY[0], GENERATION)

    assert created == [
        {"provider": "openai", "model": "gpt-6-luna", **rewrite.REWRITE_OPTIONS}
    ]


@pytest.mark.parametrize(
    ("mode", "history"), [(None, HISTORY), ("concat", HISTORY), ("llm", None)]
)
def test_llm_is_not_called_by_default_or_for_first_question(
    mode, history, queries, monkeypatch
):
    monkeypatch.setattr(
        pipeline, "rewrite_question", lambda *args: pytest.fail("LLM을 호출했습니다.")
    )
    result = pipeline.retrieve_for_evaluation(
        QUESTION, "store", _config(mode), history=history
    )

    assert queries == [pipeline.build_search_query(QUESTION, history)]
    assert "rewrite" not in result


def test_both_evaluation_modes_search_with_rewritten_question(queries, monkeypatch):
    calls = []

    def fake_rewrite(question, previous_question, generation):
        calls.append((question, previous_question))
        return {"query": REWRITTEN, "fallback": False}

    monkeypatch.setattr(pipeline, "rewrite_question", fake_rewrite)
    monkeypatch.setattr(
        pipeline,
        "generate_answer",
        lambda *args, **kwargs: {"answer": "12개월", "usage": {}, "seconds": 0.0},
    )
    config = _config("llm")
    searched = pipeline.retrieve_for_evaluation(
        QUESTION, "store", config, history=HISTORY
    )
    answered = pipeline.answer_question(QUESTION, "store", config, history=HISTORY)

    assert queries == [REWRITTEN, REWRITTEN]
    # 앞 답변은 넘기지 않습니다. 검색 단독 평가에는 앞 답변이 없기 때문입니다.
    assert calls == [(QUESTION, HISTORY[0])] * 2
    assert searched["rewrite"]["query"] == REWRITTEN
    assert answered["rewrite"]["query"] == REWRITTEN


def test_r5_config_and_invalid_value():
    config = load_config(ROOT / "configs/experiments/ret_r5_rewrite.yaml")
    assert get_retrieval_options(config).query_rewrite == "llm"

    with pytest.raises(ValueError, match="query_rewrite"):
        get_retrieval_options(_config("always"))
