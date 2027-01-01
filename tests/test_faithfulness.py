"""근거 충실도의 주장과 상태를 외부 API 없이 검증합니다."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from openai import AsyncOpenAI
from ragas.llms import llm_factory
from ragas.metrics.collections.faithfulness.util import (
    NLIStatementOutput,
    StatementGeneratorOutput,
)

from bid_mate.evaluation.faithfulness import evaluate_faithfulness

ITEM = {
    "question_id": "mock",
    "question": "사업기간과 최종 낙찰 업체는 무엇인가요?",
    "response": "사업기간은 7개월입니다.",
    "contexts": ["사업기간: 계약일로부터 7개월.", "최종 업체는 명시되지 않음."],
    "source_labels": ["예시 문서 2쪽", "예시 문서 3쪽"],
}
FACT = "사업기간은 7개월이다."
LIMITATION = "제공된 문서에서는 낙찰 업체를 확인할 수 없습니다."


def verdicts(*rows):
    return NLIStatementOutput(
        statements=[
            {"statement": statement, "reason": reason, "verdict": value}
            for statement, reason, value in rows
        ]
    )


def mocked_evaluation(monkeypatch, outputs, **changes):
    async def run():
        async with AsyncOpenAI(api_key="test-key") as client:
            judge = llm_factory("gpt-4o-mini", client=client)
            generator = AsyncMock(side_effect=outputs)
            monkeypatch.setattr(judge, "agenerate", generator)
            result = await evaluate_faithfulness({**ITEM, **changes}, judge)
            return result, generator

    return asyncio.run(run())


@pytest.mark.parametrize(
    ("response", "behavior"),
    [
        ("사업기간은 7개월입니다. " + LIMITATION, "부분 답변"),
        (LIMITATION + " 사업기간은 7개월입니다.", "거절"),
    ],
)
def test_keeps_facts_in_partial_and_withholding_responses(
    monkeypatch, response, behavior
):
    output = verdicts((FACT, "첫 청크에 사업기간 7개월이 명시됨.", 1))
    result, judge = mocked_evaluation(
        monkeypatch,
        [StatementGeneratorOutput(statements=[LIMITATION, FACT]), output],
        response=response,
    )
    assert (result["status"], result["score"], result["behavior"]) == (
        "success",
        1.0,
        behavior,
    )
    assert result["claims"] == [LIMITATION, FACT]
    assert result["excluded_claims"] == [LIMITATION]
    assert result["verdicts"] == output.model_dump()["statements"]
    assert result["context_sources"] == ITEM["source_labels"]
    prompt = judge.await_args_list[1].args[0]
    assert all(context in prompt for context in ITEM["contexts"])
    assert FACT in prompt and LIMITATION not in prompt


def test_pure_withholding_is_excluded_without_model_call(monkeypatch):
    result, judge = mocked_evaluation(
        monkeypatch, [], response=LIMITATION + "\n\n**출처:** 예시 문서"
    )
    assert (result["status"], result["reason"], result["score"]) == (
        "excluded",
        "pure_abstention",
        None,
    )
    judge.assert_not_awaited()


def test_after_decomposition_claim_free_response_skips_nli(monkeypatch):
    result, judge = mocked_evaluation(
        monkeypatch,
        [StatementGeneratorOutput(statements=[LIMITATION])],
        response=LIMITATION + " 원하시면 추가 자료를 확인해 주세요.",
    )
    assert (result["status"], result["reason"], result["score"]) == (
        "excluded",
        "pure_abstention",
        None,
    )
    assert result["excluded_claims"] == [LIMITATION]
    assert judge.await_count == 1


def test_document_wide_and_mixed_fact_claims_are_evaluated(monkeypatch):
    claims = [
        "제안요청서 원문 전체에 예산 항목이 없다.",
        "제공된 문서에서는 사업기간이 7개월이며 낙찰 업체는 확인할 수 없습니다.",
    ]
    output = verdicts(
        (claims[0], "검색 청크로 원문 전체를 판단할 수 없음.", 0),
        (claims[1], "첫 청크가 기간을 뒷받침함.", 1),
    )
    result, judge = mocked_evaluation(
        monkeypatch,
        [StatementGeneratorOutput(statements=claims), output],
        response=LIMITATION + " " + " ".join(claims),
    )
    assert (result["status"], result["score"]) == ("success", 0.5)
    assert result["excluded_claims"] == []
    assert judge.await_count == 2


@pytest.mark.parametrize(
    ("output", "status", "reason", "score"),
    [
        (verdicts((FACT, "근거가 없음.", 0)), "success", None, 0.0),
        (verdicts(), "failed", "empty_verdicts", None),
        (
            verdicts(("다른 주장이다.", "근거가 없음.", 0)),
            "failed",
            "unmatched_verdicts",
            None,
        ),
        (verdicts((FACT, "근거가 없음.", 2)), "failed", "invalid_verdict", None),
        (verdicts((FACT, "", 0)), "failed", "missing_verdict_reason", None),
        (TimeoutError(), "failed", "fact_verification_error:TimeoutError", None),
    ],
)
def test_verdict_failures_are_distinct_from_normal_zero(
    monkeypatch, output, status, reason, score
):
    result, _ = mocked_evaluation(
        monkeypatch, [StatementGeneratorOutput(statements=[FACT]), output]
    )
    assert (result["status"], result["reason"], result["score"]) == (
        status,
        reason,
        score,
    )
    assert result["claims"] == [FACT]


def test_empty_decomposition_is_failure_even_for_refusal_with_other_content(
    monkeypatch,
):
    result, judge = mocked_evaluation(
        monkeypatch,
        [StatementGeneratorOutput(statements=[])],
        response=LIMITATION + " 사업기간은 7개월입니다.",
    )
    assert (result["status"], result["reason"], result["score"]) == (
        "failed",
        "empty_claims",
        None,
    )
    assert judge.await_count == 1


@pytest.mark.parametrize(
    ("changes", "enabled", "status", "reason"),
    [
        ({}, False, "excluded", "evaluation_disabled"),
        ({"contexts": []}, True, "excluded", "missing_contexts"),
        ({"contexts": [None]}, True, "failed", "invalid_contexts"),
        ({"status": "skipped"}, True, "excluded", "generation_skipped"),
        ({"status": "failed"}, True, "failed", "generation_failed"),
        ({"response": ""}, True, "failed", "missing_response"),
        ({"question": ""}, True, "failed", "missing_question"),
    ],
)
def test_input_statuses_do_not_require_judge(changes, enabled, status, reason):
    result = asyncio.run(
        evaluate_faithfulness({**ITEM, **changes}, None, enabled=enabled)
    )
    assert (result["status"], result["reason"], result["score"]) == (
        status,
        reason,
        None,
    )


def test_ragas_receives_answer_without_citations_preserving_original(monkeypatch):
    from bid_mate.evaluation.faithfulness import TracedFaithfulness

    mock = AsyncMock(side_effect=RuntimeError("test"))
    monkeypatch.setattr(TracedFaithfulness, "ascore", mock)
    item = {**ITEM, "response": "사업기간은 7개월입니다 [1, 2]."}

    asyncio.run(
        evaluate_faithfulness(
            item, llm_factory("gpt-4o-mini", client=AsyncOpenAI(api_key="test-key"))
        )
    )

    assert mock.await_args.kwargs["response"] == "사업기간은 7개월입니다."
    assert mock.await_args.kwargs["retrieved_contexts"] == ITEM["contexts"]
    assert item["response"] == "사업기간은 7개월입니다 [1, 2]."


def test_citation_only_response_is_not_sent_to_faithfulness_judge(monkeypatch):
    from bid_mate.evaluation.faithfulness import TracedFaithfulness

    mock = AsyncMock()
    monkeypatch.setattr(TracedFaithfulness, "ascore", mock)
    record = asyncio.run(evaluate_faithfulness({**ITEM, "response": "[1]"}, object()))

    assert (record["status"], record["reason"]) == ("failed", "missing_response")
    mock.assert_not_awaited()
