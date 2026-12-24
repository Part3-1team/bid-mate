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
    assert score["key_field_recall"] == 1.0


def test_score_result_preserves_skipped_status():
    item = {"question_id": "Q004"}
    result = {"status": "skipped"}

    assert score_result(item, result) == {
        "question_id": "Q004",
        "status": "skipped",
    }


def test_score_result_reads_review_format_sources_and_alternatives():
    item = {
        "question_id": "LLM-Q000-1",
        "source_files": '["first.pdf", "second.hwp"]',
        "key_fields": "금액=1,000원;부가세=부가가치세 포함|VAT 포함",
    }
    result = {
        "status": "completed",
        "sources": [
            "first.pdf, PDF 뷰어 1쪽",
            "second.hwp, HWP 변환 PDF 기준 3쪽",
        ],
        "response": "금액은 1000원이며 VAT 포함입니다.",
    }

    score = score_result(item, result)

    assert score["source_recall"] == 1.0
    assert score["key_field_match"] is True


def test_score_result_fails_when_no_alternative_matches():
    item = {
        "question_id": "LLM-Q000-1",
        "source_files": '["first.pdf"]',
        "key_fields": "부가세=부가가치세 포함|VAT 포함",
    }
    result = {
        "status": "completed",
        "sources": [],
        "response": "부가세는 별도입니다.",
    }

    score = score_result(item, result)

    assert score["source_recall"] == 0.0
    assert score["key_field_match"] is False
    assert score["key_field_recall"] == 0.0


def test_score_main_reads_review_format_dataset(tmp_path, monkeypatch, capsys):
    from bid_mate.evaluation import score as score_module

    dataset_path = tmp_path / "review.jsonl"
    dataset_path.write_text(
        json.dumps(
            {
                "case_id": "LLM-Q000",
                "turn_id": "1",
                "question": "사업 기간은?",
                "reviewed_answer": "12개월",
                "source_files": '["first.pdf"]',
                "key_fields": "기간=12개월",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    result_path = tmp_path / "result.jsonl"
    result_path.write_text(
        json.dumps(
            {
                "question_id": "LLM-Q000-1",
                "status": "completed",
                "sources": ["first.pdf, PDF 뷰어 2쪽"],
                "response": "사업 기간은 12개월입니다.",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        score_module,
        "load_evaluation_config",
        lambda: {"evaluation": {"dataset_path": dataset_path}},
    )
    monkeypatch.setattr("sys.argv", ["score", str(result_path)])

    score_module.main()

    output = capsys.readouterr().out
    assert "'question_id': 'LLM-Q000-1'" in output
    assert "'source_recall': 1.0" in output
    assert "'key_field_match': True" in output
    assert "'key_field_recall': 1.0" in output


def test_score_result_gives_partial_key_field_score():
    item = {
        "question_id": "LLM-Q000-1",
        "source_files": '["first.pdf"]',
        "key_fields": "금액=1,000원;기간=12개월|1년;부가세=VAT 포함",
    }
    result = {
        "status": "completed",
        "sources": ["first.pdf, PDF 뷰어 1쪽"],
        "response": "금액은 1000원이고 기간은 1년입니다.",
    }

    score = score_result(item, result)

    assert score["key_field_match"] is False
    assert score["key_field_recall"] == 2 / 3


def test_score_result_returns_none_without_key_fields():
    item = {
        "question_id": "LLM-Q000-1",
        "source_files": '["first.pdf"]',
        "key_fields": "",
    }
    result = {
        "status": "completed",
        "sources": ["first.pdf, PDF 뷰어 1쪽"],
        "response": "답변입니다.",
    }

    score = score_result(item, result)

    assert score["key_field_match"] is None
    assert score["key_field_recall"] is None
