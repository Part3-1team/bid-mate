"""정답 근거 평가(evaluation.oracle_context)와 실험 설정 테스트. 외부 API를 호출하지 않습니다."""

import json

import pytest

from bid_mate import pipeline
from bid_mate.config import ROOT, load_config
from bid_mate.evaluation import run as evaluation_run
from bid_mate.evaluation.oracle import build_oracle_hits
from bid_mate.evaluation.score import normalize_for_match, parse_evidence_quotes
from bid_mate.generation.openai import _generation_options, generation_features

EXPERIMENTS = ROOT / "configs" / "experiments"


def _evidence(quote, source="a.hwp", location="HWP 섹션 2", **extra):
    return {"quote": quote, "source_file": source, "location": location, **extra}


def _item(**extra):
    return {"question_id": "Q1", "llm_answerability": "답변 가능", **extra}


# ---------- 근거를 hits로 바꾸기 ----------


def test_oracle_hits_follow_retrieval_format():
    item = _item(
        reviewed_evidence=json.dumps(
            [
                _evidence("사업기간: 12개월"),
                _evidence("사업비 1억원", "b.pdf", "PDF 페이지 4"),
                _evidence("사업기간: 12개월"),
            ],
            ensure_ascii=False,
        ),
        llm_evidence=[_evidence("쓰지 않는 근거")],
    )

    assert build_oracle_hits(item) == [
        {
            "rank": 1,
            "chunk_id": "oracle-Q1-1",
            "document_id": "a.hwp",
            "text": "사업기간: 12개월",
            "score": 0.0,
            "metadata": {"source": "a.hwp", "section": 2},
        },
        {
            "rank": 2,
            "chunk_id": "oracle-Q1-2",
            "document_id": "b.pdf",
            "text": "사업비 1억원",
            "score": 0.0,
            "metadata": {"source": "b.pdf", "page": 3},
        },
    ]


@pytest.mark.parametrize("reviewed", ["", "[]", [_evidence("검수 근거")]])
def test_oracle_uses_same_evidence_as_scoring(reviewed):
    item = _item(
        reviewed_evidence=reviewed,
        llm_evidence=[
            _evidence("맞는 근거", quote_matches_original=True),
            _evidence("틀린 근거", quote_matches_original=False),
        ],
    )

    texts = [normalize_for_match(hit["text"]) for hit in build_oracle_hits(item)]
    assert texts == parse_evidence_quotes(item)


def test_unanswerable_without_evidence_has_no_hits():
    assert build_oracle_hits(_item(llm_answerability="답변 불가")) == []


def test_missing_evidence_or_source_is_an_error():
    with pytest.raises(ValueError, match="Q1: 답변해야"):
        build_oracle_hits(_item())
    with pytest.raises(ValueError, match="source_file"):
        build_oracle_hits(_item(reviewed_evidence=[{"quote": "근거"}]))
    with pytest.raises(ValueError, match="Q1: 정답 근거 칸이 JSON"):
        build_oracle_hits(_item(reviewed_evidence="그냥 적은 글"))


# ---------- 평가 실행 ----------


def _write_config(tmp_path, rows, **evaluation):
    dataset = tmp_path / "eval.jsonl"
    dataset.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows),
        encoding="utf-8",
    )
    config = {
        "base": str(ROOT / "configs" / "evaluation.yaml"),
        "evaluation": {
            "dataset_path": str(dataset),
            "output_dir": str(tmp_path / "out"),
            "oracle_context": True,
            **evaluation,
        },
    }
    path = tmp_path / "oracle.yaml"
    path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    return path


def _row(question_id, turn="단일", **extra):
    return {
        "question_id": question_id,
        "question": f"질문 {question_id}",
        "answer": "답",
        "turn": turn,
        **extra,
    }


def _forbid(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("정답 근거 평가에서 부르면 안 되는 함수가 호출됐습니다.")

    monkeypatch.setattr(evaluation_run, "prepare_index", fail)
    monkeypatch.setattr(pipeline, "retrieve_documents", fail)


def test_oracle_run_generates_from_evidence_without_retrieval(tmp_path, monkeypatch):
    rows = [
        _row("Q1", llm_answerability="답변 가능", reviewed_evidence=[_evidence("가")]),
        _row(
            "Q2",
            "다중 턴 (Q1)",
            llm_answerability="답변 가능",
            reviewed_evidence=[_evidence("나")],
        ),
        _row("Q3", llm_answerability="답변 불가"),
    ]
    _forbid(monkeypatch)
    real_generate = pipeline.generate_answer
    calls = []

    def fake_generate(question, hits, config, **kwargs):
        if not hits:
            return real_generate(question, hits, config, **kwargs)
        calls.append((question, [hit["text"] for hit in hits]))
        return {"answer": "생성 답변", "sources": ["a"], "usage": {}, "seconds": 0.1}

    monkeypatch.setattr(pipeline, "generate_answer", fake_generate)

    evaluation_run.main(["--config", str(_write_config(tmp_path, rows))])

    [output] = list((tmp_path / "out" / "runs").glob("*/run_*.jsonl"))
    results = [json.loads(line) for line in output.read_text("utf-8").splitlines()]
    assert [r["mode"] for r in results] == ["oracle_context"] * 3
    assert [r["contexts"] for r in results] == [["가"], ["나"], []]
    assert results[2]["response"] == "검색 결과가 없어 확인할 수 없습니다."
    assert calls[0] == ("질문 Q1", ["가"])
    assert "이전 답변: 생성 답변" in calls[1][0]
    assert calls[1][1] == ["나"]


def test_oracle_run_rejects_bad_settings_before_generation(tmp_path, monkeypatch):
    _forbid(monkeypatch)
    monkeypatch.setattr(
        evaluation_run, "answer_question", lambda *a, **k: pytest.fail("생성 호출")
    )
    no_evidence = _write_config(tmp_path, [_row("Q1")])
    with pytest.raises(ValueError, match="정답 근거가 없습니다"):
        evaluation_run.main(["--config", str(no_evidence)])

    both = _write_config(tmp_path, [_row("Q1")], retrieval_only=True)
    with pytest.raises(ValueError, match="함께 켤 수 없습니다"):
        evaluation_run.main(["--config", str(both)])

    not_boolean = _write_config(tmp_path, [_row("Q1")], oracle_context="yes")
    with pytest.raises(TypeError, match="oracle_context"):
        evaluation_run.main(["--config", str(not_boolean)])


# ---------- 실험 설정 파일 ----------


def _flatten(value, prefix=""):
    if not isinstance(value, dict):
        return {prefix: value}
    flat = {}
    for key, child in value.items():
        flat.update(_flatten(child, f"{prefix}.{key}" if prefix else key))
    return flat


@pytest.mark.parametrize(
    ("name", "base", "changes"),
    [
        (
            "gen_effort_medium",
            "v2_parsed_800",
            {"generation.reasoning_effort": "medium", "generation.temperature": None},
        ),
        ("gen_oracle", "v2_parsed_800", {"evaluation.oracle_context": True}),
        ("gen_v2a", "v2_parsed_800", {"generation.prompt": "v2a"}),
        ("gen_v2", "gen_v2a", {"generation.prompt": "v2"}),
        ("gen_history", "gen_v2", {"generation.history_mode": "messages"}),
        ("gen_citations", "gen_history", {"generation.citations": True}),
    ],
)
def test_experiment_changes_only_one_setting(name, base, changes):
    config = load_config(EXPERIMENTS / f"{name}.yaml")
    before = _flatten(load_config(EXPERIMENTS / f"{base}.yaml"))
    after = _flatten(config)
    before.pop("config_file")
    after.pop("config_file")

    changed = {key: after[key] for key in after if after[key] != before.get(key, "")}
    assert changed == changes
    assert before.keys() <= after.keys()
    # 모델이 거절하는 옵션 조합이 아닌지 API 호출 없이 확인합니다.
    _generation_options(config["generation"])
    generation_features(config["generation"])
