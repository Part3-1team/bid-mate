"""저장된 평가 결과를 API 호출 없이 연결하고 채점합니다."""

import asyncio
import json

import pytest

from bid_mate.evaluation.results import evaluate_records, score_with_ragas
from bid_mate.evaluation.visualization import make_report, results_frame, save_scores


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


def test_report_omits_overall_abstention_accuracy(dataset):
    row = evaluate_records(dataset, [{"question_id": "Q1", "status": "failed"}])[0]
    report = make_report(results_frame([row]))
    assert "abstention_ok" not in report["지표"].tolist()


def test_save_scores_converts_nested_nan_to_null(tmp_path):
    path = tmp_path / "scores.jsonl"
    save_scores([{"score": float("nan"), "nested": [1, {"score": float("nan")}]}], path)
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "score": None,
        "nested": [1, {"score": None}],
    }


def test_ragas_uses_latest_diagnostics_and_saves_progress(tmp_path, monkeypatch):
    import openai
    import ragas.llms

    from bid_mate.evaluation import factual_correctness, faithfulness

    async def factual(item, judge):
        return {"score": None, "status": "failed", "reason": "scoring_error"}

    async def faith(item, judge):
        assert item["source_labels"] == ["first.pdf, PDF 뷰어 1쪽"]
        return {"score": 0.5, "status": "success", "claims": ["근거"]}

    monkeypatch.setattr(openai, "AsyncOpenAI", lambda: object())
    monkeypatch.setattr(ragas.llms, "llm_factory", lambda *args, **kwargs: object())
    monkeypatch.setattr(factual_correctness, "evaluate_factual_correctness", factual)
    monkeypatch.setattr(faithfulness, "evaluate_faithfulness", faith)
    path = tmp_path / "progress.jsonl"
    rows = [
        {
            "question_id": "Q1",
            "status": "completed",
            "sources": ["first.pdf, PDF 뷰어 1쪽"],
        }
    ]

    result = asyncio.run(score_with_ragas(rows, "judge-model", progress_path=path))

    assert result[0]["factual_correctness"] is None
    assert result[0]["factual_correctness_detail"]["reason"] == "scoring_error"
    assert result[0]["faithfulness"] == 0.5
    assert json.loads(path.read_text(encoding="utf-8"))["judge_model"] == "judge-model"
    with pytest.raises(FileExistsError):
        asyncio.run(score_with_ragas(rows, "judge-model", progress_path=path))


def test_subset_report_splits_existing_added_and_total(dataset):
    from bid_mate.evaluation.visualization import (
        make_subset_report,
        subset_abstention_summary,
    )

    added = {**dataset[0], "question_id": "Q2", "subset": "v2_added"}
    dataset[0]["subset"] = "v1"
    results = [
        {
            "question_id": "Q1",
            "status": "completed",
            "response": "금액은 1,000원이고 부가세 포함입니다.",
            "sources": ["first.pdf, PDF 뷰어 1쪽", "second.hwp, 2쪽"],
        },
        {"question_id": "Q2", "status": "failed"},
    ]
    rows = evaluate_records([dataset[0], added], results)
    assert [row["subset"] for row in rows] == ["v1", "v2_added"]

    report = make_subset_report(results_frame(rows))
    assert list(report.columns.get_level_values(0).unique()) == [
        "v1 (1문항)",
        "v2_added (1문항)",
        "전체 (2문항)",
    ]
    assert report.loc["source_recall", ("v1 (1문항)", "평균")] == 1.0
    assert report.loc["source_recall", ("v2_added (1문항)", "채점 문항 수")] == 0
    assert report.loc["source_recall", ("전체 (2문항)", "채점 문항 수")] == 1

    summary = subset_abstention_summary(rows)
    assert list(summary) == ["v1", "v2_added", "전체"]
    assert summary["v1"]["answerable_correct"] == 1
    assert summary["v2_added"]["answerable_total"] == 0


def test_subset_report_without_subset_shows_total_only(dataset):
    from bid_mate.evaluation.visualization import make_subset_report

    rows = evaluate_records(dataset, [{"question_id": "Q1", "status": "failed"}])
    report = make_subset_report(results_frame(rows))
    assert list(report.columns.get_level_values(0).unique()) == ["전체 (1문항)"]


def test_plot_subset_summary_draws_each_group_in_report_order(dataset, monkeypatch):
    import matplotlib.pyplot as plt

    from bid_mate.evaluation import visualization

    monkeypatch.setattr(visualization.plt, "show", lambda: None)
    plt.switch_backend("Agg")
    plt.close("all")
    added = {**dataset[0], "question_id": "Q2", "subset": "v2_added"}
    dataset[0]["subset"] = "v1"
    results = [
        {
            "question_id": question_id,
            "status": "completed",
            "response": "금액은 1,000원이고 부가세 포함입니다.",
            "sources": sources,
        }
        for question_id, sources in (
            ("Q1", ["first.pdf, PDF 뷰어 1쪽", "second.hwp, 2쪽"]),
            ("Q2", ["first.pdf, PDF 뷰어 1쪽"]),
        )
    ]
    frame = results_frame(evaluate_records([dataset[0], added], results))

    visualization.plot_subset_summary(frame)

    ax = plt.gca()
    legend = ax.get_legend()
    assert legend is not None
    labels = [text.get_text() for text in legend.get_texts()]
    assert labels == ["v1 (1문항)", "v2_added (1문항)", "전체 (2문항)"]
    metrics = [text.get_text() for text in ax.get_yticklabels()]
    row = metrics.index("source_recall")
    widths = [bars[row].get_width() for bars in ax.containers]
    assert widths == [1.0, 0.5, 0.75]
    plt.close("all")


def test_plot_subset_summary_skips_without_subset(dataset, capsys):
    import matplotlib.pyplot as plt

    from bid_mate.evaluation.visualization import plot_subset_summary

    plt.switch_backend("Agg")
    plt.close("all")
    rows = evaluate_records(dataset, [{"question_id": "Q1", "status": "failed"}])
    plot_subset_summary(results_frame(rows))

    assert "생략" in capsys.readouterr().out
    assert plt.get_fignums() == []
