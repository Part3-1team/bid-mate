"""외부 호출 없이 사실 정확도 진단과 상태를 검증합니다."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from openai import AsyncOpenAI
from ragas.llms import llm_factory
from ragas.metrics.collections.factual_correctness.util import (
    ClaimDecompositionOutput,
    NLIStatementOutput,
)

from bid_mate.evaluation.factual_correctness import evaluate_factual_correctness

SAMPLE = {
    "question_id": "LLM-Q022-1",
    "expected_behavior": "답변",
    "response": "중앙, 서울, 대전, 대구, 광주 등 5곳입니다.",
    "reference": "대상은 중앙, 서울, 대전, 대구, 광주이며 총 5곳입니다.",
}


def verdict(value):
    return NLIStatementOutput(
        statements=[
            {"statement": "대상은 총 5곳이다.", "reason": "모의 판정", "verdict": value}
        ]
    )


def evaluate_with_mock(monkeypatch, outputs):
    async def run():
        async with AsyncOpenAI(api_key="test-key") as client:
            judge = llm_factory("gpt-4o-mini", client=client)
            mock = AsyncMock(side_effect=outputs)
            monkeypatch.setattr(judge, "agenerate", mock)
            return await evaluate_factual_correctness(SAMPLE, judge)

    return asyncio.run(run())


@pytest.mark.parametrize("value", [0, 1])
def test_records_both_directions_and_keeps_valid_zero(monkeypatch, value):
    claims = ClaimDecompositionOutput(claims=["대상은 총 5곳이다."])
    record = evaluate_with_mock(
        monkeypatch, [claims, verdict(value), claims, verdict(value)]
    )

    assert (record["status"], record["score"], record["reason"]) == (
        "success",
        value,
        None,
    )
    assert record["review_reason"] == "historical_zero_despite_matching_answer"
    assert list(record["directions"]) == [
        "response_to_reference",
        "reference_to_response",
    ]
    for trace in record["directions"].values():
        assert trace["claims"] == claims.claims
        assert trace["verdicts"] == verdict(value).model_dump()["statements"]


@pytest.mark.parametrize(
    ("first_outputs", "reason"),
    [
        ([ClaimDecompositionOutput(claims=[])], "empty_claims"),
        (
            [
                ClaimDecompositionOutput(claims=["대상은 총 5곳이다."]),
                NLIStatementOutput(statements=[]),
            ],
            "empty_verdicts",
        ),
    ],
)
def test_empty_judge_output_is_failed_even_when_other_direction_is_valid(
    monkeypatch, first_outputs, reason
):
    claims = ClaimDecompositionOutput(claims=["대상은 총 5곳이다."])
    record = evaluate_with_mock(monkeypatch, [*first_outputs, claims, verdict(1)])

    assert record["status"] == "failed"
    assert record["reason"] == f"response_to_reference:{reason}"
    assert record["score"] is None
    assert record["directions"]["reference_to_response"]["verdicts"]


def test_judge_exception_keeps_completed_claims(monkeypatch):
    claims = ClaimDecompositionOutput(claims=["대상은 총 5곳이다."])
    record = evaluate_with_mock(monkeypatch, [claims, TimeoutError()])

    assert record["status"] == "failed"
    assert (
        record["reason"] == "response_to_reference:fact_verification_error:TimeoutError"
    )
    assert record["score"] is None
    assert record["directions"]["response_to_reference"]["claims"] == claims.claims


@pytest.mark.parametrize(
    ("changes", "enabled", "status", "reason"),
    [
        ({}, False, "excluded", "evaluation_disabled"),
        ({"expected_behavior": "거절"}, True, "excluded", "expected_abstention"),
        ({"response": " "}, True, "failed", "missing_response"),
        ({"reference": None}, True, "failed", "missing_reference"),
    ],
)
def test_excluded_and_missing_inputs_do_not_use_judge(changes, enabled, status, reason):
    record = asyncio.run(
        evaluate_factual_correctness({**SAMPLE, **changes}, None, enabled=enabled)
    )

    assert (record["status"], record["reason"], record["score"]) == (
        status,
        reason,
        None,
    )
    assert record["directions"] == {}


def test_ragas_receives_answer_without_citations_preserving_original(monkeypatch):
    from bid_mate.evaluation.factual_correctness import TracedFactualCorrectness

    mock = AsyncMock(side_effect=RuntimeError("test"))
    monkeypatch.setattr(TracedFactualCorrectness, "ascore", mock)
    item = {**SAMPLE, "response": "기간은 7개월 [1], 예산은 1억 원입니다 [2, 3]."}

    asyncio.run(
        evaluate_factual_correctness(
            item, llm_factory("gpt-4o-mini", client=AsyncOpenAI(api_key="test-key"))
        )
    )

    assert mock.await_args.kwargs["response"] == "기간은 7개월, 예산은 1억 원입니다."
    assert item["response"] == "기간은 7개월 [1], 예산은 1억 원입니다 [2, 3]."


def test_citation_only_response_is_not_sent_to_factual_judge(monkeypatch):
    from bid_mate.evaluation.factual_correctness import TracedFactualCorrectness

    mock = AsyncMock()
    monkeypatch.setattr(TracedFactualCorrectness, "ascore", mock)
    record = asyncio.run(
        evaluate_factual_correctness({**SAMPLE, "response": "[1]"}, object())
    )

    assert (record["status"], record["reason"]) == ("failed", "missing_response")
    mock.assert_not_awaited()
