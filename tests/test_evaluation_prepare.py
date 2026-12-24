import json

import pytest

from bid_mate.evaluation import run as evaluation_run
from bid_mate.evaluation.dataset import prepare_evaluation_rows


def test_prepare_connects_follow_up_question():
    rows = [
        {
            "case_id": "TEST-Q1",
            "turn_id": "1",
            "question": "첫 질문",
            "reviewed_answer": "첫 답안",
        },
        {
            "case_id": "TEST-Q1",
            "turn_id": "2",
            "question": "후속 질문",
            "reviewed_answer": "둘째 답안",
        },
    ]

    result = prepare_evaluation_rows(rows)

    assert result[0]["question_id"] == "TEST-Q1-1"
    assert result[0]["turn"] == "단일"
    assert result[1]["question_id"] == "TEST-Q1-2"
    assert result[1]["turn"] == "다중 턴 (TEST-Q1-1)"


def test_prepare_rejects_empty_reviewed_answer():
    rows = [
        {
            "case_id": "TEST-Q1",
            "turn_id": "1",
            "question": "첫 질문",
            "reviewed_answer": "",
        }
    ]

    with pytest.raises(ValueError, match="검수 답변이 비어 있습니다"):
        prepare_evaluation_rows(rows)


def test_empty_answer_stops_before_index_creation(tmp_path, monkeypatch):
    dataset_path = tmp_path / "evaluation.jsonl"
    row = {
        "case_id": "TEST-Q1",
        "turn_id": "1",
        "question": "첫 질문",
        "reviewed_answer": "",
    }

    dataset_path.write_text(
        json.dumps(row, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    config = {
        "evaluation": {
            "dataset_path": dataset_path,
        }
    }

    monkeypatch.setattr(
        evaluation_run,
        "load_evaluation_config",
        lambda: config,
    )

    def unexpected_prepare_index(config):
        pytest.fail("검수 답변 확인 전에 인덱스 생성이 실행됐습니다.")

    monkeypatch.setattr(
        evaluation_run,
        "prepare_index",
        unexpected_prepare_index,
    )

    with pytest.raises(ValueError, match="검수 답변이 비어 있습니다"):
        evaluation_run.main([])
