"""질문 라우팅(R9) 테스트. 외부 API를 호출하지 않습니다."""

from types import SimpleNamespace

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from openai import OpenAIError

from bid_mate import pipeline
from bid_mate.config import ROOT, load_config
from bid_mate.generation.previous import answer_from_previous
from bid_mate.retrieval import route
from bid_mate.retrieval.search import get_retrieval_options

GENERATION = {"provider": "openai", "model": "gpt-6-luna"}
HISTORY = ("가상시 챗봇 사업의 예산은?", "1억 원입니다.")
SEARCHED = [{"chunk_id": "a-0", "document_id": "a.hwp", "text": "본문", "score": 1.0}]


def _config(mode=None):
    retrieval = {"top_k": 5, **({"query_route": mode} if mode else {})}
    return {"retrieval": retrieval, "generation": GENERATION}


def _llm(text):
    return GenericFakeChatModel(messages=iter([AIMessage(text)]))


@pytest.fixture(autouse=True)
def matcher(monkeypatch):
    """'가상시'가 나온 질문만 문서를 찾은 것으로 봅니다."""
    fake = SimpleNamespace(find=lambda text: ["a.hwp"] if "가상시" in text else [])
    monkeypatch.setattr(route, "get_document_matcher", lambda store: fake)


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_retrieve(query, store, config):
        seen.append("search")
        return {"hits": SEARCHED}

    def fake_generate(question, hits, config, **kwargs):
        seen.append("generate")
        return {"answer": "검색 답변", "sources": [], "usage": {}, "seconds": 0.0}

    def fake_previous(question, previous_answer, generation):
        seen.append(("previous", previous_answer))
        return {"answer": "요약", "sources": [], "usage": {}, "seconds": 0.0}

    monkeypatch.setattr(pipeline, "retrieve_documents", fake_retrieve)
    monkeypatch.setattr(pipeline, "generate_answer", fake_generate)
    monkeypatch.setattr(pipeline, "answer_from_previous", fake_previous)
    return seen


@pytest.mark.parametrize(
    ("question", "history", "action", "method"),
    [
        ("안녕하세요", None, "chat", "rule"),
        ("고마워", HISTORY, "chat", "rule"),
        ("요약해줘", None, "search", "first_question"),
        ("가상시 사업을 요약해줘", HISTORY, "search", "document_name"),
    ],
)
def test_clear_questions_do_not_call_llm(question, history, action, method):
    # llm이 None인데 호출하면 _create_llm이 실제 모델을 만들므로 막아 둡니다.
    llm = SimpleNamespace(invoke=lambda *args: pytest.fail("LLM을 호출했습니다."))
    result = route.route_question(question, history, "store", _config("llm"), llm)

    assert result == {"action": action, "method": method}


@pytest.mark.parametrize(
    ("text", "action", "fallback"),
    [
        ("previous", "previous", False),
        (" Chat\n", "chat", False),
        ("search", "search", False),
        ("", "search", True),
        ("previous 또는 search", "search", True),
    ],
)
def test_unclear_llm_output_falls_back_to_search(text, action, fallback):
    result = route.route_question("정리해줘", HISTORY, "s", _config("llm"), _llm(text))

    assert (result["action"], result["fallback"]) == (action, fallback)


def test_api_error_falls_back_to_search():
    def fail(messages):
        raise OpenAIError("연결 실패")

    llm = SimpleNamespace(invoke=fail)
    result = route.route_question("정리해줘", HISTORY, "s", _config("llm"), llm)

    assert (result["action"], result["fallback"]) == ("search", True)


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ("search", ["search", "generate"]),
        ("previous", [("previous", HISTORY[1])]),
        ("chat", []),
    ],
)
def test_pipeline_follows_action(action, expected, calls, monkeypatch):
    monkeypatch.setattr(pipeline, "route_question", lambda *args: {"action": action})
    result = pipeline.answer_question(
        "정리해줘", "store", _config("llm"), history=HISTORY, include_details=True
    )

    assert calls == expected
    assert result["route"] == {"action": action}
    assert result["answer"]
    assert result["contexts"] == (["본문"] if action == "search" else [])


@pytest.mark.parametrize(
    ("mode", "hits"), [(None, None), ("none", None), ("llm", SEARCHED)]
)
def test_routing_is_off_by_default_and_when_hits_are_given(
    mode, hits, calls, monkeypatch
):
    monkeypatch.setattr(
        pipeline, "route_question", lambda *args: pytest.fail("판단했습니다.")
    )
    result = pipeline.answer_question(
        "고마워", "store", _config(mode), history=HISTORY, hits=hits
    )

    assert calls[-1] == "generate"
    assert "route" not in result


@pytest.mark.parametrize(
    ("history", "extra", "expected"),
    [
        # 첫 질문, 라우팅과 재작성을 모두 끈 후속 질문은 질문 그대로 남깁니다.
        (None, {}, ("그 사업의 기간은?", "새 답변")),
        (HISTORY, {}, ("그 사업의 기간은?", "새 답변")),
        # 라우팅을 꺼도 재작성한 질문을 남깁니다.
        (
            HISTORY,
            {"rewrite": {"query": "가상시 챗봇 사업의 기간은?"}},
            ("가상시 챗봇 사업의 기간은?", "새 답변"),
        ),
        (
            HISTORY,
            {
                "route": {"action": "search"},
                "rewrite": {"query": "가상시 챗봇 사업의 기간은?"},
            },
            ("가상시 챗봇 사업의 기간은?", "새 답변"),
        ),
        (HISTORY, {"route": {"action": "previous"}}, (HISTORY[0], "새 답변")),
        (HISTORY, {"route": {"action": "chat"}}, HISTORY),
        (None, {"route": {"action": "chat"}}, None),
    ],
)
def test_next_history_keeps_project_name(history, extra, expected):
    result = {"answer": "새 답변", **extra}

    assert pipeline.next_history("그 사업의 기간은?", history, result) == expected


def test_previous_answer_is_only_context_and_loses_citation_numbers():
    seen = []

    def invoke(messages):
        seen.extend(messages)
        return AIMessage("5개월입니다.")

    result = answer_from_previous(
        "요약해줘",
        "5개월 이내 [1, 2]입니다.【3】 【출처: a.hwp, 1번째 구역, [2]·[3]】",
        GENERATION,
        SimpleNamespace(invoke=invoke),
    )

    assert "5개월 이내입니다. 【출처: a.hwp, 1번째 구역】" in seen[1].content
    assert result["answer"] == "5개월입니다."
    assert result["sources"] == []


def test_empty_previous_reply_is_error():
    with pytest.raises(ValueError, match="빈 답변"):
        answer_from_previous("요약해줘", "답변", GENERATION, _llm(" "))


def test_r9_config_changes_only_query_route():
    final = load_config(ROOT / "configs/experiments/final_g0.yaml")
    routed = load_config(ROOT / "configs/experiments/ret_r9_query_route.yaml")

    assert get_retrieval_options(final).query_route == "llm"
    # R8을 채택하기 전의 최종 설정에 라우팅만 더한 실험입니다.
    assert routed["retrieval"] == {**final["retrieval"], "short_names": False}
    for name in ("chunking", "embedding", "generation"):
        assert routed[name] == final[name]
    with pytest.raises(ValueError, match="query_route"):
        get_retrieval_options(_config("always"))
