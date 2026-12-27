"""저장된 평가 결과를 API 호출 없이 연결하고 채점합니다."""

import pytest

from bid_mate.evaluation.results import evaluate_records


@pytest.fixture
def dataset():
    return [
        {
            "question_id": "Q1",
            "question": "금액과 부가세는?",
            "answer": "1000원, 포함",
            "source_files": "first.pdf;second.hwp",
            "key_fields": "금액=1,000원;부가세=VAT 포함|부가세 포함",
            "expected_behavior": "답변",
            "turn": "단일",
        }
    ]


def test_evaluates_partial_score_and_rank(dataset):
    result = {
        "question_id": "Q1",
        "question": "금액과 부가세는?",
        "status": "completed",
        "response": "금액은 1000원입니다.",
        "sources": ["first.pdf, PDF 뷰어 1쪽"],
        "ranked_sources": ["other.pdf", "first.pdf"],
        "usage": {"input_tokens": 10},
    }
    row = evaluate_records(dataset, [result])[0]
    assert row["source_recall"] == 0.5
    assert row["mrr"] == 0.5
    assert row["key_field_match"] is False
    assert row["key_field_recall"] == 0.5
    assert row["abstention_ok"] == 1.0
    assert row["input_tokens"] == 10


def test_failed_result_is_not_a_zero(dataset):
    row = evaluate_records(dataset, [{"question_id": "Q1", "status": "failed"}])[0]
    assert row["source_recall"] is None
    assert row["key_field_recall"] is None
    assert row["mrr"] is None


def test_mismatched_question_is_rejected(dataset):
    with pytest.raises(ValueError, match="질문이 다릅니다"):
        evaluate_records(dataset, [{"question_id": "Q1", "question": "다른 질문"}])


def test_evidence_and_expected_behavior_use_main_score(dataset):
    dataset[0]["expected_behavior"] = ""
    dataset[0]["llm_answerability"] = "답변 불가"
    row = evaluate_records(
        dataset,
        [
            {
                "question_id": "Q1",
                "status": "completed",
                "response": "확인할 수 없습니다",
                "sources": [],
                "contexts": ["문서 내용"],
            }
        ],
    )[0]
    assert row["expected_behavior"] == "거절"
    assert row["actual_behavior"] == "거절"
    assert row["abstention_ok"] == 1.0
    assert row["evidence_recall"] is None
