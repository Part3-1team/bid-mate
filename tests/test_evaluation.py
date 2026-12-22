"""평가셋 읽기와 기본 채점을 확인합니다."""

import json

from bid_mate.evaluation.dataset import load_dataset
from bid_mate.evaluation.score import score_result


def test_load_dataset_reads_jsonl(tmp_path):
    path = tmp_path / "evaluation.jsonl"
    rows = [{"question_id": "Q001"}, {"question_id": "Q002"}]
    path.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n",
        encoding="utf-8",
    )

    assert load_dataset(path) == rows


def test_score_result_checks_sources_and_key_fields():
    item = {
        "question_id": "Q001",
        "source_files": "first.hwp;second.hwp",
        "key_fields": "금액=150,000,000",
    }
    result = {
        "status": "completed",
        "sources": ["first.hwp, HWP 변환 PDF 기준 1쪽"],
        "response": "금액은 150000000원입니다.",
    }

    score = score_result(item, result)

    assert score["source_recall"] == 0.5
    assert score["key_field_match"] is True


def test_score_result_preserves_skipped_status():
    item = {"question_id": "Q004"}
    result = {"status": "skipped"}

    assert score_result(item, result) == {
        "question_id": "Q004",
        "status": "skipped",
    }
