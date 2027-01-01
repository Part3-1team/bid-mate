"""평가 결과 문항별 비교(bid_mate.evaluation.compare) 테스트. API를 호출하지 않습니다."""

import json

import pytest

from bid_mate.evaluation import compare


def _row(question_id, question_type, recall, *, turn="단일", total=4, mrr=None):
    return {
        "question_id": question_id,
        "question_type": question_type,
        "turn": turn,
        "evidence_recall": recall,
        "evidence_mrr": recall if mrr is None else mrr,
        "evidence_total": total,
    }


BASE = [
    _row("Q1", "사실 추출형", 0.5),
    _row("Q2", "조건 검색형", 0.25),
    _row("Q3", "목록 추출형", 1.0),
    _row("Q4", "다중 턴형", 0.0),
    _row("Q4-2", "다중 턴형", 0.0, turn="다중 턴 (Q4)"),
    _row("Q5", "답변 불가형", None, total=0),
]
METRICS = ("evidence_recall", "evidence_mrr")


# ---------- 질문 범위 ----------


@pytest.mark.parametrize(
    ("question_type", "scope"),
    [
        ("사실 추출형", "단일 문서"),
        ("요약형", "단일 문서"),
        ("조건 검색형", "다중 문서"),
        ("비교·종합형", "다중 문서"),
        ("다중 턴형", "대화 맥락"),
        ("답변 불가형", "답변 가능 여부"),
        ("새 유형", "미분류"),
        (None, "미분류"),
    ],
)
def test_question_scope_follows_chunking_notebook(question_type, scope):
    assert compare.question_scope(question_type) == scope


def test_follow_up_is_second_turn_only():
    assert compare.is_follow_up({"turn": "다중 턴 (Q4)"})
    assert not compare.is_follow_up({"turn": "단일"})
    assert not compare.is_follow_up({})


# ---------- 문항별 비교 ----------


def test_same_results_are_all_same_or_unscored():
    compared = compare.compare_runs(BASE, BASE, METRICS)
    summary = compare.summarize_comparison(compared, METRICS)

    assert summary.loc["evidence_recall", "같음"] == 5
    assert summary.loc["evidence_recall", "채점 안 됨"] == 1
    assert summary.loc["evidence_recall", "좋아짐"] == 0
    assert summary.loc["evidence_recall", "차이"] == 0
    assert not summary.loc["evidence_recall", "차이 3 이상"]


def test_counts_improved_and_worsened_questions():
    new = [
        _row("Q1", "사실 추출형", 1.0),
        _row("Q2", "조건 검색형", 0.5),
        _row("Q3", "목록 추출형", 0.75),
        _row("Q4", "다중 턴형", 0.5),
        _row("Q4-2", "다중 턴형", 0.5, turn="다중 턴 (Q4)"),
        _row("Q5", "답변 불가형", None, total=0),
    ]
    compared = compare.compare_runs(BASE, new, METRICS)
    summary = compare.summarize_comparison(compared, METRICS)

    assert summary.loc["evidence_recall", "좋아짐"] == 4
    assert summary.loc["evidence_recall", "나빠짐"] == 1
    assert summary.loc["evidence_recall", "차이"] == 3
    assert summary.loc["evidence_recall", "차이 3 이상"]
    assert summary.loc["evidence_recall", "2문항 이상 나빠진 유형"] == "없음"
    by_id = {row["question_id"]: row for row in compared}
    assert by_id["Q2"]["scope"] == "다중 문서"
    assert by_id["Q3"]["evidence_recall_change"] == "나빠짐"
    # 찾은 근거 수 = 근거 Recall × 근거 수
    assert by_id["Q1"]["found_base"] == 2
    assert by_id["Q1"]["found_new"] == 4
    assert compare.found_evidence_total(compared) == {
        "기준": 2 + 1 + 4 + 0 + 0,
        "비교": 4 + 2 + 3 + 2 + 2,
        "문항 수": 5,
    }


def test_flags_question_type_with_two_worse_questions():
    base = [_row("A", "조건 확인형", 1.0), _row("B", "조건 확인형", 1.0)]
    new = [_row("A", "조건 확인형", 0.5), _row("B", "조건 확인형", 0.0)]

    compared = compare.compare_runs(base, new, METRICS)
    summary = compare.summarize_comparison(compared, METRICS)

    assert summary.loc["evidence_recall", "2문항 이상 나빠진 유형"] == "조건 확인형"


def test_unscored_on_one_side_is_not_counted_as_change():
    base = [_row("A", "요약형", None)]
    new = [_row("A", "요약형", 0.5)]

    [row] = compare.compare_runs(base, new, METRICS)

    assert row["evidence_recall_change"] == "채점 안 됨"
    assert row["found_base"] is None


def test_boolean_metric_is_compared_as_number():
    base = [{"question_id": "A", "question_type": "요약형", "evidence_hit": False}]
    new = [{"question_id": "A", "question_type": "요약형", "evidence_hit": True}]

    [row] = compare.compare_runs(base, new, ("evidence_hit",))

    assert row["evidence_hit_change"] == "좋아짐"


def test_exclude_follow_ups_drops_second_turns():
    compared = compare.compare_runs(BASE, BASE, METRICS, exclude_follow_ups=True)

    assert "Q4-2" not in {row["question_id"] for row in compared}
    assert len(compared) == 5


def test_only_common_questions_are_compared():
    compared = compare.compare_runs(BASE, BASE[:2], METRICS)

    assert [row["question_id"] for row in compared] == ["Q1", "Q2"]


def test_duplicate_question_id_is_error():
    with pytest.raises(ValueError, match="중복"):
        compare.compare_runs([BASE[0], BASE[0]], BASE, METRICS)


# ---------- 묶음별 평균 ----------


def test_summarize_by_group_reports_scope_and_type_means():
    table = compare.summarize_by_group(BASE, METRICS)

    assert table.loc[("전체", "전체"), "문항"] == 6
    assert table.loc[("전체", "전체"), "evidence_recall 채점 수"] == 5
    assert table.loc[("범위", "대화 맥락"), "문항"] == 2
    assert table.loc[("범위", "단일 문서"), "evidence_recall"] == pytest.approx(0.75)
    assert table.loc[("유형", "조건 검색형"), "evidence_recall"] == pytest.approx(0.25)

    without = compare.summarize_by_group(BASE, METRICS, exclude_follow_ups=True)
    assert without.loc[("범위", "대화 맥락"), "문항"] == 1


# ---------- 비교 가능 여부 ----------


def _result(question_id, **extra):
    return {
        "question_id": question_id,
        "status": "completed",
        "dataset": {"name": "eval.jsonl", "sha256": "a" * 64},
        "settings": {"retrieval": {"top_k": 5}, "chunking": {"chunk_size": 500}},
        "evaluation_settings": {"retrieval_only": True, "strip_markup": False},
        "mode": "retrieval_only",
        **extra,
    }


def test_check_comparable_reports_changed_settings_only():
    base = [_result("Q1"), _result("Q2")]
    new = [
        _result(
            "Q1", settings={"retrieval": {"top_k": 10}, "chunking": {"chunk_size": 500}}
        ),
        _result("Q2"),
    ]

    warnings, changed = compare.check_comparable(base, new)

    assert warnings == []
    assert changed == ["retrieval.top_k: 5 → 10"]


def test_check_comparable_warns_on_unfair_comparison():
    base = [_result("Q1"), _result("Q2")]
    new = [
        _result(
            "Q1",
            dataset={"name": "other.jsonl", "sha256": "b" * 64},
            evaluation_settings={"retrieval_only": True, "strip_markup": True},
        ),
        _result("Q3", status="failed"),
    ]

    warnings, _ = compare.check_comparable(base, new)
    text = " ".join(warnings)

    assert "문항 집합" in text
    assert "완료되지 않은" in text
    assert "평가셋" in text
    assert "strip_markup" in text


# ---------- 명령 실행 ----------


def test_main_scores_and_prints_comparison(tmp_path, capsys):
    dataset = tmp_path / "eval.jsonl"
    items = [
        {
            "question_id": "Q1",
            "question": "사업기간은?",
            "answer": "12개월",
            "turn": "단일",
            "question_type": "사실 추출형",
            "source_files": json.dumps(["a.hwp"]),
            "llm_answerability": "답변 가능",
            "reviewed_evidence": json.dumps(
                [{"quote": "사업기간: 12개월"}, {"quote": "착수일부터"}]
            ),
        }
    ]
    dataset.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in items),
        encoding="utf-8",
    )

    def write_result(path, contexts):
        result = _result(
            "Q1",
            question="사업기간은?",
            response=None,
            sources=["a.hwp, HWP 1번째 구역"],
            contexts=contexts,
            ranked_sources=["a.hwp"],
        )
        path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        return path

    base = write_result(tmp_path / "base.jsonl", ["사업기간: 12개월"])
    new = write_result(tmp_path / "new.jsonl", ["사업기간: 12개월 착수일부터"])

    compare.main([str(base), str(new), "--dataset", str(dataset)])

    output = capsys.readouterr().out
    assert "채택 기준" in output
    assert "{'기준': 1, '비교': 2, '문항 수': 1}" in output
    assert "달라진 문항 (1개)" in output
    assert "Q1" in output


def test_compare_uses_same_markup_setting_for_scores_and_evidence_counts():
    dataset = [
        {
            "question_id": "Q1",
            "question": "기간은?",
            "source_files": "",
            "key_fields": "",
            "reviewed_evidence": [
                {"quote": "기간 12개월"},
                {"quote": "**기간** 12개월"},
            ],
        }
    ]
    results = [
        {
            "question_id": "Q1",
            "status": "completed",
            "response": "12개월",
            "sources": [],
            "contexts": ["| 기간 | 12개월 |"],
        }
    ]

    before = compare.score_results(dataset, results, strip_markup=False)[0]
    after = compare.score_results(dataset, results, strip_markup=True)[0]

    assert (before["evidence_total"], before["evidence_recall"]) == (2, 0.0)
    assert (after["evidence_total"], after["evidence_recall"]) == (1, 1.0)
    assert compare.found_evidence(after) == 1


def test_compare_cli_uses_config_markup_with_dataset_override(tmp_path, monkeypatch):
    from bid_mate.config import ROOT

    dataset = tmp_path / "eval.jsonl"
    dataset.write_text(
        json.dumps(
            {
                "question_id": "Q1",
                "question": "기간?",
                "answer": "12개월",
                "turn": "단일",
                "reviewed_evidence": [{"quote": "기간 12개월"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    results = tmp_path / "results.jsonl"
    results.write_text(
        json.dumps(
            {
                "question_id": "Q1",
                "question": "기간?",
                "status": "completed",
                "sources": [],
                "response": "12개월",
                "contexts": ["|기간|12개월|"],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    config = tmp_path / "config.yaml"
    config.write_text(
        f"base: {ROOT / 'configs/evaluation.yaml'}\nevaluation: {{strip_markup: true}}\n",
        encoding="utf-8",
    )
    seen = []
    original = compare.score_results

    def capture(*args, **kwargs):
        rows = original(*args, **kwargs)
        seen.append((kwargs["strip_markup"], rows[0]["evidence_recall"]))
        return rows

    monkeypatch.setattr(compare, "score_results", capture)
    compare.main(
        [str(results), str(results), "--dataset", str(dataset), "--config", str(config)]
    )
    assert seen == [(True, 1.0), (True, 1.0)]


# ---------- 정답 문서 수·묶음 ----------


@pytest.mark.parametrize(
    ("question_type", "source_files", "scope"),
    [
        ("비교·종합형", '["a.hwp"]', "단일 문서"),
        ("비교·종합형", '["a.hwp", "b.hwp"]', "다중 문서"),
        ("정보 종합형", ["a.hwp", "b.hwp"], "다중 문서"),
        ("다중 턴형", '["a.hwp"]', "대화 맥락"),
        ("답변 불가형", '["a.hwp"]', "답변 가능 여부"),
        ("비교·종합형", "", "다중 문서"),
    ],
)
def test_scope_uses_number_of_gold_documents(question_type, source_files, scope):
    assert compare.question_scope(question_type, source_files) == scope


def test_groups_include_subset_only_when_present():
    rows = [
        {**_row("Q1", "사실 추출형", 0.5), "subset": "v1"},
        {**_row("Q2", "사실 추출형", 1.0), "subset": "v2_added"},
    ]
    table = compare.summarize_by_group(rows, METRICS)

    assert table.loc[("묶음", "v1"), "evidence_recall"] == 0.5
    assert table.loc[("묶음", "v2_added"), "evidence_recall"] == 1.0
    assert "묶음" not in compare.summarize_by_group(BASE, METRICS).index.levels[0]


# ---------- 실행 정보와 파일 저장 ----------


def _saved_run(path, contexts, **extra):
    record = {
        "question_id": "Q1",
        "question": "기간?",
        "status": "completed",
        "response": "12개월",
        "sources": [],
        "contexts": contexts,
        "latency": 1.5,
        "config_file": f"configs/{path.stem}.yaml",
        **extra,
    }
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_describe_run_adds_rewrite_cost_and_marks_missing_values(tmp_path):
    row = {"status": "completed", "cost_usd": 0.01, "rewrite": {"cost_usd": 0.002}}

    info = compare.describe_run(tmp_path / "run_01.jsonl", [row])

    assert info["LLM 비용 합계"] == "$0.0120"
    assert info["결과 파일"] == f"{tmp_path.name}/run_01.jsonl"
    assert info["인덱스"] == info["코드 버전"] == info["질문당 시간(중앙값)"] == "-"
    assert info["질문당 시간(평균 / 최대)"] == info["답변 토큰(최대)"] == "-"


def test_describe_run_reports_time_and_longest_tokens(tmp_path):
    rows = [
        {
            "status": "completed",
            "latency": latency,
            "generation_seconds": latency - 1,
            "usage": {"output_tokens": output, "total_tokens": 5000 + output},
        }
        for latency, output in ((2.0, 100), (6.0, 1200))
    ]

    info = compare.describe_run(tmp_path / "run_01.jsonl", rows)

    assert info["질문당 시간(평균 / 최대)"] == "4.00초 / 6.00초"
    assert info["답변 생성 시간(평균)"] == "3.00초"
    assert info["답변 토큰(최대)"] == "1,200"
    assert info["입력+답변 토큰(최대)"] == "6,200"


def test_index_and_code_changes_are_listed_only_when_both_recorded():
    old = [{"question_id": "Q1", "status": "completed"}]
    first = [{**old[0], "index": "aaa", "code_version": "c1"}]
    second = [{**old[0], "index": "bbb", "code_version": "c1"}]

    assert compare.check_comparable(old, first) == ([], [])
    assert compare.check_comparable(first, second) == ([], ["index: aaa → bbb"])


def test_output_saves_markdown_without_source_text(tmp_path, capsys):
    dataset = tmp_path / "eval.jsonl"
    item = {
        "question_id": "Q1",
        "question": "기간?",
        "answer": "12개월",
        "turn": "단일",
        "question_type": "사실 추출형",
        "reviewed_evidence": [{"quote": "기간 12개월"}],
    }
    dataset.write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
    base = _saved_run(tmp_path / "base.jsonl", ["없음"], index="aaa")
    new = _saved_run(tmp_path / "new.jsonl", ["기간 12개월"], index="aaa")
    output = tmp_path / "reports" / "비교.md"
    argv = [base, new, "--dataset", str(dataset), "--output", str(output)]

    compare.main(argv)

    text = output.read_text(encoding="utf-8")
    assert "| 설정 파일 | base.yaml | new.yaml |" in text
    assert "| evidence_recall | 1 | 0 | 0 | 0 | 1 | 아니요 | 없음 |" in text
    assert "| Q1 | 사실 추출형 | 단일 문서 | 0.0 | 1.0 |" in text
    assert "12개월" not in text
    assert "비교 결과 저장" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        compare.main(argv)
