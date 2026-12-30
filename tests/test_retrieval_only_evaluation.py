"""검색 단독 평가(evaluation.retrieval_only) 테스트. 외부 API를 호출하지 않습니다."""

import json

import pytest

from bid_mate import pipeline
from bid_mate.config import ROOT
from bid_mate.evaluation import run as evaluation_run
from bid_mate.evaluation.results import evaluate_records
from bid_mate.evaluation.score import score_result

HITS = [
    {
        "rank": 1,
        "chunk_id": "a-0",
        "document_id": "a.hwp",
        "text": "사업기간: 12개월",
        "score": -0.1,
        "metadata": {"source": "a.hwp", "section": 1},
    },
    {
        "rank": 2,
        "chunk_id": "b-3",
        "document_id": "b.pdf",
        "text": "입찰 마감일은 5월 1일",
        "score": -0.2,
        "metadata": {"source": "b.pdf", "page": 2},
    },
]


def _write_dataset(path):
    rows = [
        {"question_id": "Q1", "question": "질문1", "answer": "답1", "turn": "단일"},
        {
            "question_id": "Q2",
            "question": "그건?",
            "answer": "답2",
            "turn": "다중 턴 (Q1)",
        },
    ]
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows),
        encoding="utf-8",
    )
    return path


def _write_config(tmp_path, *, retrieval_only="true", save_results="true"):
    dataset = _write_dataset(tmp_path / "eval.jsonl")
    path = tmp_path / "retrieval_only.yaml"
    path.write_text(
        f"base: {ROOT / 'configs' / 'evaluation.yaml'}\n"
        f"logging: {{save_results: {save_results}}}\n"
        f"evaluation: {{dataset_path: {dataset}, output_dir: {tmp_path / 'out'}, "
        f"retrieval_only: {retrieval_only}}}\n",
        encoding="utf-8",
    )
    return path


def _read_results(tmp_path):
    [output] = list((tmp_path / "out" / "runs").glob("*/run_*.jsonl"))
    return [
        json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()
    ]


def _fail_generation(*args, **kwargs):
    pytest.fail("검색 단독 평가에서 답변 생성이 호출됐습니다.")


# ---------- 평가 실행 ----------


def test_retrieval_only_run_skips_generation_and_saves_hits(tmp_path, monkeypatch):
    config_path = _write_config(tmp_path)
    monkeypatch.setattr(evaluation_run, "prepare_index", lambda cfg: "store")
    monkeypatch.setattr(evaluation_run, "_resume_fingerprint", lambda *args: "test")
    monkeypatch.setattr(evaluation_run, "answer_question", _fail_generation)
    monkeypatch.setattr(pipeline, "generate_answer", _fail_generation)
    queries = []

    def fake_retrieve(query, store, cfg):
        queries.append(query)
        return {"query": query, "hits": HITS}

    monkeypatch.setattr(pipeline, "retrieve_documents", fake_retrieve)

    evaluation_run.main(["--config", str(config_path)])

    results = _read_results(tmp_path)
    assert [r["status"] for r in results] == ["completed", "completed"]
    first = results[0]
    assert first["mode"] == "retrieval_only"
    assert first["response"] is None
    assert first["contexts"] == ["사업기간: 12개월", "입찰 마감일은 5월 1일"]
    assert first["ranked_sources"] == ["a.hwp", "b.pdf"]
    assert first["sources"] == ["a.hwp, HWP 1번째 구역", "b.pdf, PDF 뷰어 3쪽"]
    assert first["latency"] == first["retrieval_seconds"]
    assert "usage" not in first
    assert "generation_seconds" not in first
    assert first["evaluation_settings"] == {
        "retrieval_only": True,
        "strip_markup": False,
    }
    # 후속 질문은 앞 질문을 이어 붙여 검색합니다(생성 평가와 같은 검색 질문).
    assert queries == ["질문1", "질문1 그건?"]


def test_retrieval_only_requires_saved_results(tmp_path, monkeypatch):
    config_path = _write_config(tmp_path, save_results="false")
    monkeypatch.setattr(
        evaluation_run,
        "prepare_index",
        lambda cfg: pytest.fail("설정 오류 전에 인덱스를 만들었습니다."),
    )

    with pytest.raises(ValueError, match="save_results"):
        evaluation_run.main(["--config", str(config_path)])


def test_retrieval_only_must_be_boolean(tmp_path):
    config_path = _write_config(tmp_path, retrieval_only='"yes"')

    with pytest.raises(TypeError, match="retrieval_only"):
        evaluation_run.main(["--config", str(config_path)])


def test_resume_rejects_results_from_other_mode(tmp_path, monkeypatch):
    config_path = _write_config(tmp_path)
    previous = tmp_path / "previous.jsonl"
    previous.write_text(
        json.dumps(
            {
                "question_id": "Q1",
                "question": "질문1",
                "response": "생성 답변",
                "sources": [],
                "status": "completed",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        evaluation_run,
        "prepare_index",
        lambda cfg: pytest.fail("설정 오류 전에 인덱스를 만들었습니다."),
    )

    with pytest.raises(ValueError, match="평가 방식"):
        evaluation_run.main(["--config", str(config_path), "--resume", str(previous)])


def test_retrieval_only_defaults_to_false():
    config = evaluation_run.load_evaluation_config()

    assert evaluation_run.get_retrieval_only(config) is False


# ---------- 검색 함수 ----------


def test_build_search_query_joins_previous_question_only():
    assert pipeline.build_search_query("질문") == "질문"
    assert (
        pipeline.build_search_query("그건?", ("앞 질문", "앞 답변")) == "앞 질문 그건?"
    )


def test_retrieval_matches_answer_question_retrieval(monkeypatch):
    queries = []

    def fake_retrieve(query, store, cfg):
        queries.append(query)
        return {"query": query, "hits": HITS}

    def fake_generate(question, hits, cfg):
        return {
            "answer": "답",
            "sources": list(dict.fromkeys(pipeline.source_label(hit) for hit in hits)),
            "usage": {},
            "seconds": 0.0,
        }

    monkeypatch.setattr(pipeline, "retrieve_documents", fake_retrieve)
    monkeypatch.setattr(pipeline, "generate_answer", fake_generate)
    config = {"logging": {"save_results": False}}
    history = ("앞 질문", "앞 답변")

    answered = pipeline.answer_question(
        "그건?", None, config, history=history, include_details=True
    )
    monkeypatch.setattr(pipeline, "generate_answer", _fail_generation)
    searched = pipeline.retrieve_for_evaluation("그건?", None, config, history=history)

    assert queries == ["앞 질문 그건?", "앞 질문 그건?"]
    for name in ("sources", "contexts", "ranked_sources"):
        assert searched[name] == answered[name]
    assert searched["retrieval_seconds"] >= 0


def test_retrieval_with_no_hits_returns_empty_lists(monkeypatch):
    monkeypatch.setattr(
        pipeline,
        "retrieve_documents",
        lambda query, store, cfg: {"query": query, "hits": []},
    )

    searched = pipeline.retrieve_for_evaluation("질문", None, {})

    assert searched["sources"] == []
    assert searched["contexts"] == []
    assert searched["ranked_sources"] == []


# ---------- 채점 ----------

ITEM = {
    "question_id": "Q1",
    "question": "사업기간은?",
    "answer": "12개월",
    "source_files": json.dumps(["a.hwp"]),
    "key_fields": "기간=12개월",
    "llm_answerability": "답변 가능",
    "reviewed_evidence": json.dumps([{"quote": "사업기간: 12개월"}]),
    "turn": "단일",
}
RETRIEVAL_RESULT = {
    "question_id": "Q1",
    "question": "사업기간은?",
    "response": None,
    "sources": ["a.hwp, HWP 1번째 구역"],
    "contexts": ["사업기간: 12개월"],
    "ranked_sources": ["a.hwp"],
    "status": "completed",
    "mode": "retrieval_only",
}


def test_score_result_skips_answer_metrics_for_retrieval_only():
    score = score_result(ITEM, RETRIEVAL_RESULT)

    assert score["source_recall"] == 1.0
    assert score["evidence_recall"] == 1.0
    assert score["evidence_mrr"] == 1.0
    assert score["key_field_match"] is None
    assert score["key_field_recall"] is None
    assert score["actual_behavior"] is None


def test_evaluate_records_keeps_answer_metrics_empty_for_retrieval_only():
    [row] = evaluate_records([ITEM], [RETRIEVAL_RESULT])

    assert row["mrr"] == 1.0
    assert row["evidence_hit"] is True
    assert row["abstention_ok"] is None
    assert row["key_field_recall"] is None
