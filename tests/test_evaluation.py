"""평가셋 읽기와 기본 채점을 확인합니다."""

import json

import pytest

from bid_mate.evaluation.dataset import load_dataset
from bid_mate.evaluation.score import (
    classify_abstention,
    is_refusal,
    score_result,
    summarize_abstention,
)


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


def test_score_result_checks_evidence_in_ranked_contexts():
    item = {
        "question_id": "LLM-Q000-1",
        "source_files": '["first.pdf"]',
        "key_fields": "",
        "llm_answerability": "답변 가능",
        "reviewed_evidence": json.dumps(
            [
                {"quote": "사업예산 : 1,000원\n(VAT 포함)"},
                {"quote": "사업기간: 12개월"},
            ],
            ensure_ascii=False,
        ),
    }
    result = {
        "status": "completed",
        "sources": ["first.pdf, PDF 뷰어 1쪽"],
        "response": "답변입니다.",
        "contexts": [
            "보안 요구사항",
            "사업 개요\n사업예산 :  1,000원 (VAT 포함)",
        ],
    }

    score = score_result(item, result)

    # 정답 문서는 찾았지만 근거 두 문장 중 하나만 2위 청크에 있습니다.
    assert score["source_recall"] == 1.0
    assert score["evidence_recall"] == 0.5
    assert score["evidence_hit"] is True
    assert score["evidence_mrr"] == 0.5


def test_score_result_uses_matched_llm_evidence_without_review():
    item = {
        "question_id": "LLM-Q000-1",
        "source_files": '["first.pdf"]',
        "key_fields": "",
        "reviewed_evidence": "",
        "llm_evidence": json.dumps(
            [
                {"quote": "원문과 다른 문장", "quote_matches_original": False},
                {"quote": "사업기간: 12개월", "quote_matches_original": True},
            ],
            ensure_ascii=False,
        ),
    }
    result = {
        "status": "completed",
        "sources": [],
        "response": "답변입니다.",
        "contexts": ["무관한 청크"],
    }

    score = score_result(item, result)

    assert score["evidence_recall"] == 0.0
    assert score["evidence_hit"] is False
    assert score["evidence_mrr"] == 0.0


def test_score_result_skips_evidence_for_unanswerable_or_missing_contexts():
    item = {
        "question_id": "LLM-Q000-1",
        "source_files": '["first.pdf"]',
        "key_fields": "",
        "reviewed_evidence": json.dumps([{"quote": "사업기간: 12개월"}]),
    }
    result = {"status": "completed", "sources": [], "response": "답변입니다."}

    # 검색 청크를 저장하지 않은 결과는 채점하지 않습니다.
    assert score_result(item, result)["evidence_recall"] is None

    unanswerable = {**item, "llm_answerability": "답변 불가"}
    with_contexts = {**result, "contexts": ["사업기간: 12개월"]}
    score = score_result(unanswerable, with_contexts)

    assert score["evidence_recall"] is None
    assert score["evidence_hit"] is None
    assert score["evidence_mrr"] is None


def test_score_result_judges_expected_and_actual_behavior():
    item = {
        "question_id": "LLM-Q015-1",
        "source_files": "[]",
        "key_fields": "",
        "llm_answerability": "답변 불가",
    }
    refused = {
        "status": "completed",
        "sources": [],
        "response": "**제공된 문서에서 확인할 수 없습니다.**",
    }
    answered = {**refused, "response": "사업 기간은 12개월입니다."}

    assert score_result(item, refused)["expected_behavior"] == "거절"
    assert score_result(item, refused)["actual_behavior"] == "거절"
    assert score_result(item, answered)["actual_behavior"] == "답변"

    # '부분 답변 가능'은 있는 만큼 답해야 하므로 기대 행동이 '답변'입니다.
    partial = {**item, "llm_answerability": "부분 답변 가능"}
    assert score_result(partial, answered)["expected_behavior"] == "답변"


def test_score_result_rejects_unknown_answerability():
    item = {
        "question_id": "LLM-Q000-1",
        "source_files": "[]",
        "key_fields": "",
        "llm_answerability": "모름",
    }
    result = {"status": "completed", "sources": [], "response": "답변입니다."}

    with pytest.raises(ValueError, match="llm_answerability"):
        score_result(item, result)


def test_summarize_abstention_separates_answerable_and_unanswerable():
    scores = (
        [{"expected_behavior": "답변", "actual_behavior": "답변"}] * 40
        + [{"expected_behavior": "거절", "actual_behavior": "답변"}] * 3
        + [{"status": "skipped"}]
    )

    summary = summarize_abstention(scores)

    # 전체 정확도는 40/43 = 0.93이지만, 거절해야 할 문항은 하나도 거절하지 못했습니다.
    assert summary["answerable_accuracy"] == 1.0
    assert (summary["answerable_correct"], summary["answerable_total"]) == (40, 40)
    assert summary["abstention_recall"] == 0.0
    assert (summary["abstention_correct"], summary["abstention_total"]) == (0, 3)
    assert summary["balanced_accuracy"] == 0.5


def test_summarize_abstention_returns_none_without_unanswerable():
    summary = summarize_abstention(
        [{"expected_behavior": "답변", "actual_behavior": "답변"}]
    )

    assert summary["abstention_recall"] is None
    assert summary["balanced_accuracy"] is None


@pytest.mark.parametrize(
    ("response", "status", "expected"),
    [
        ("문서에는 실제 낙찰 업체가 기재되어 있지 않습니다.", "completed", "거절"),
        ("문서만으로는 실제 운영 성과를 확인할 수 없습니다.", "completed", "거절"),
        (
            "최종 계약 금액은 확인할 수 없습니다. 문서에는 소요예산이 기재되어 있습니다.",
            "completed",
            "거절",
        ),
        (
            "기간은 120일입니다. 다만 예산은 확인할 수 없습니다.",
            "completed",
            "부분 답변",
        ),
        ("예산은 확인할 수 없습니다.\n- 기간: 120일", "completed", "부분 답변"),
        ("기간은 120일입니다.", "completed", "답변"),
        (" ", "completed", "빈 응답"),
        (float("nan"), "completed", "빈 응답"),
        (None, "failed", "실행 실패"),
    ],
)
def test_classify_abstention(response, status, expected):
    assert classify_abstention(response, status) == expected
    if status == "completed":
        assert is_refusal(response) == (expected == "거절")


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ("금액은 5억 원입니다.[1] 기간은 문서에서 찾을 수 없습니다.", "부분 답변"),
        ("금액은 5억 원입니다.[1, 2]기간은 문서에서 찾을 수 없습니다.", "부분 답변"),
        ("금액은 5억 원입니다[1]. 기간은 문서에서 찾을 수 없습니다.", "부분 답변"),
        ("금액은 5억 원입니다.[1] 기간은 12개월입니다.[2]", "답변"),
        ("문서에서 찾을 수 없습니다.[1]", "거절"),
        ("[1] 문서에서 찾을 수 없습니다.", "거절"),
    ],
)
def test_classify_abstention_ignores_citation_numbers(response, expected):
    assert classify_abstention(response) == expected


def test_summarize_abstention_counts_partial_and_excludes_unscored():
    scores = [
        {"expected_behavior": "답변", "actual_behavior": "부분 답변"},
        {"expected_behavior": "답변", "actual_behavior": "빈 응답"},
        {"expected_behavior": "거절", "actual_behavior": "실행 실패"},
        {"expected_behavior": "거절", "actual_behavior": "부분 답변"},
    ]
    summary = summarize_abstention(scores)
    assert (summary["answerable_correct"], summary["answerable_total"]) == (1, 1)
    assert (summary["abstention_correct"], summary["abstention_total"]) == (0, 1)


def test_score_main_prints_abstention_by_subset(tmp_path, monkeypatch, capsys):
    from bid_mate.evaluation import score as score_module

    rows = [
        {"subset": "v1", "case_id": "LLM-Q000"},
        {"subset": "v2_added", "case_id": "LLM-Q001"},
    ]
    dataset_path = tmp_path / "review.jsonl"
    dataset_path.write_text(
        "".join(
            json.dumps(
                {
                    **row,
                    "turn_id": "1",
                    "question": "사업 기간은?",
                    "reviewed_answer": "12개월",
                    "source_files": '["first.pdf"]',
                    "key_fields": "기간=12개월",
                    "llm_answerability": "답변 가능",
                },
                ensure_ascii=False,
            )
            + "\n"
            for row in rows
        ),
        encoding="utf-8",
    )
    result_path = tmp_path / "result.jsonl"
    result_path.write_text(
        "".join(
            json.dumps(
                {
                    "question_id": f"{row['case_id']}-1",
                    "status": "completed",
                    "sources": ["first.pdf, PDF 뷰어 2쪽"],
                    "response": "사업 기간은 12개월입니다.",
                },
                ensure_ascii=False,
            )
            + "\n"
            for row in rows
        ),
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
    assert "'subset': 'v1'" in output
    assert "거절 평가 (v1, 1문항):" in output
    assert "거절 평가 (v2_added, 1문항):" in output
    assert "거절 평가 (전체, 2문항):" in output


def test_group_by_subset_marks_missing_values():
    from bid_mate.evaluation.score import group_by_subset

    groups = group_by_subset([{"subset": "v1"}, {"subset": None}, {"subset": " "}])
    assert {name: len(rows) for name, rows in groups.items()} == {
        "v1": 1,
        "미지정": 2,
        "전체": 3,
    }
    assert list(group_by_subset([{"question_id": "Q1"}])) == ["전체"]


@pytest.mark.parametrize(
    ("response", "contexts", "expected"),
    [
        ("사업기간은 150일입니다 [1].", ["사업기간 150일"], "검증 통과"),
        ("사업기간은 50일입니다 [1].", ["사업기간 150일"], "검증 실패"),
        ("사업기간은 150일입니다.", ["사업기간 150일"], "검증 실패"),
        ("사업기간은 150일입니다 [2].", ["사업기간 150일"], "검증 실패"),
        ("사업기간은 150일입니다 [1].", None, None),
    ],
)
def test_verification_in_score_result(response, contexts, expected):
    item = {"question_id": "Q001", "source_files": "", "key_fields": ""}
    result = {
        "status": "completed",
        "sources": [],
        "response": response,
        "contexts": contexts,
    }

    score = score_result(item, result)

    assert score["verification_status"] == expected
    assert score["verify_ok"] is (None if expected is None else expected == "검증 통과")
    assert result["response"] == response


def test_verification_uses_deduplicated_doc_block_contexts():
    item = {"question_id": "Q001", "source_files": "", "key_fields": ""}
    result = {
        "status": "completed",
        "sources": [],
        "response": "기간 150일 [2]",
        "contexts": ["기간 150일", "기간 150일"],
        "settings": {"generation": {"context_format": "doc_block"}},
    }

    score = score_result(item, result)

    assert score["verification_status"] == "검증 실패"
    assert score["verification_detail"]["bad_citations"] == [2]


def test_verification_excludes_retrieval_only():
    item = {"question_id": "Q001", "source_files": "", "key_fields": ""}
    result = {
        "status": "completed",
        "sources": [],
        "response": None,
        "contexts": ["기간 150일"],
        "mode": "retrieval_only",
    }

    assert score_result(item, result)["verification_status"] is None
