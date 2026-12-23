"""API 호출 없이 설정·CLI·인덱스 재사용·평가 연결을 확인합니다."""

import importlib.util
import json

import pytest
import yaml
from langchain_core.embeddings import DeterministicFakeEmbedding

from bid_mate import pipeline
from bid_mate.config import ROOT, load_config
from bid_mate.evaluation import run as evaluation_run
from bid_mate.retrieval import index as index_module

RAG_SECTIONS = ("chunking", "embedding", "retrieval", "generation")


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


# ---------- 설정 로딩·검증 ----------


def test_baseline_config_loads_with_root_paths():
    config = load_config()
    assert config["config_file"] == "configs/baseline.yaml"
    assert config["data"]["zip_path"] == ROOT / "data" / "raw" / "files.zip"
    assert "evaluation" not in config


def test_evaluation_config_uses_baseline_rag_settings():
    baseline = load_config()
    evaluation = evaluation_run.load_evaluation_config()

    for name in RAG_SECTIONS:
        assert evaluation[name] == baseline[name]
    assert evaluation["data"]["zip_path"] == baseline["data"]["zip_path"]
    # 평가 문서 목록은 실험에 따라 바꿀 수 있습니다.
    assert isinstance(evaluation["data"]["selected_files"], list)
    assert evaluation["config_file"] == "configs/evaluation.yaml"
    config_path = ROOT / "configs" / "evaluation.yaml"
    config_data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    configured_dataset = config_data["evaluation"]["dataset_path"]

    assert evaluation["evaluation"]["dataset_path"] == ROOT / configured_dataset
    assert evaluation["evaluation"]["output_dir"] == ROOT / "outputs"


def test_base_merges_sections_and_replaces_lists(tmp_path):
    _write(
        tmp_path / "base.yaml",
        "data: {zip_path: a.zip, selected_files: [a.hwp, b.hwp]}\n"
        "chunking: {chunk_size: 500, chunk_overlap: 100}\n"
        "embedding: {provider: openai, model: e}\n"
        "retrieval: {top_k: 5}\n"
        "generation: {provider: openai, model: g}\n",
    )
    child = _write(
        tmp_path / "child.yaml",
        "base: base.yaml\ndata: {selected_files: [c.hwp]}\nretrieval: {top_k: 3}\n",
    )

    config = load_config(child)

    assert config["data"]["selected_files"] == ["c.hwp"]
    assert config["data"]["zip_path"] == ROOT / "a.zip"
    assert config["retrieval"] == {"top_k": 3}
    assert config["chunking"] == {"chunk_size": 500, "chunk_overlap": 100}


def test_circular_base_is_rejected(tmp_path):
    _write(tmp_path / "a.yaml", "base: b.yaml\n")
    _write(tmp_path / "b.yaml", "base: a.yaml\n")
    with pytest.raises(ValueError, match="base"):
        load_config(tmp_path / "a.yaml")


@pytest.mark.parametrize("top_k", [0, -1, "5", True, None])
def test_invalid_top_k_is_rejected(tmp_path, top_k):
    path = _write(
        tmp_path / "bad.yaml",
        "data: {zip_path: a.zip}\nembedding: {}\ngeneration: {}\n"
        "chunking: {chunk_size: 10, chunk_overlap: 1}\n"
        f"retrieval: {{top_k: {json.dumps(top_k)}}}\n",
    )
    with pytest.raises(ValueError, match="top_k"):
        load_config(path)


def test_evaluation_config_requires_dataset_path(tmp_path):
    path = _write(
        tmp_path / "eval.yaml",
        f"base: {ROOT / 'configs' / 'baseline.yaml'}\nevaluation: {{}}\n",
    )
    with pytest.raises(ValueError, match="dataset_path"):
        evaluation_run.load_evaluation_config(path)


# ---------- CLI → pipeline 연결 ----------


def _load_cli():
    spec = importlib.util.spec_from_file_location("cli", ROOT / "app" / "cli.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cli_uses_baseline_config_and_pipeline(monkeypatch, capsys):
    cli = _load_cli()
    calls = []
    config = {"name": "baseline"}
    monkeypatch.setattr(cli, "load_config", lambda: config)
    monkeypatch.setattr(
        cli, "prepare_index", lambda cfg: calls.append("prepare") or "store"
    )

    def fake_answer(question, store, cfg):
        calls.append(("answer", question, store, cfg))
        return {"answer": "답변", "sources": ["a.hwp, 1쪽"]}

    monkeypatch.setattr(cli, "answer_question", fake_answer)
    inputs = iter(["", "질문", "exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    cli.main()

    assert calls == ["prepare", ("answer", "질문", "store", config)]
    assert "답변" in capsys.readouterr().out


# ---------- 인덱스 생성·재사용 ----------


def _index_config(zip_path, **chunking):
    return {
        "data": {"zip_path": zip_path, "selected_files": ["a.hwp"]},
        "chunking": {"chunk_size": 500, "chunk_overlap": 100, **chunking},
        "embedding": {"provider": "openai", "model": "e"},
        "retrieval": {"top_k": 5},
        "generation": {"provider": "openai", "model": "g"},
    }


def test_index_dir_changes_only_with_index_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(index_module, "ROOT", tmp_path)
    zip_path = tmp_path / "files.zip"
    zip_path.write_bytes(b"zip")
    config = _index_config(zip_path)
    first = index_module.get_index_dir(config)

    config["retrieval"]["top_k"] = 3
    config["generation"]["model"] = "other"
    assert index_module.get_index_dir(config) == first

    assert index_module.get_index_dir(_index_config(zip_path, chunk_size=400)) != first

    zip_path.write_bytes(b"changed zip")
    assert index_module.get_index_dir(_index_config(zip_path)) != first


def test_prepare_index_builds_once_then_reuses(tmp_path, monkeypatch):
    monkeypatch.setattr(index_module, "ROOT", tmp_path)
    zip_path = tmp_path / "files.zip"
    zip_path.write_bytes(b"zip")
    config = _index_config(zip_path)
    parsed = []

    def fake_parse(cfg):
        parsed.append(True)
        return [{"document_id": "a.hwp", "text": "가" * 30, "metadata": {"page": 0}}]

    monkeypatch.setattr(pipeline, "parse_documents", fake_parse)
    monkeypatch.setattr(
        pipeline, "create_embeddings", lambda cfg: DeterministicFakeEmbedding(size=8)
    )

    first = pipeline.prepare_index(config)
    second = pipeline.prepare_index(config)

    assert len(parsed) == 1
    assert (index_module.get_index_dir(config) / "meta.json").is_file()
    assert first.index.ntotal == second.index.ntotal == 1


# ---------- 실행 기록 ----------


def test_run_log_records_config_and_targets(tmp_path, monkeypatch):
    log_path = tmp_path / "runs.jsonl"
    monkeypatch.setattr(pipeline, "RUN_LOG", log_path)
    hit = {"chunk_id": "a.hwp__0001", "score": -0.5}
    monkeypatch.setattr(pipeline, "retrieve_documents", lambda q, s, c: {"hits": [hit]})
    monkeypatch.setattr(
        pipeline,
        "generate_answer",
        lambda q, h, c: {"answer": "답", "sources": [], "usage": {}, "seconds": 0.1},
    )
    config = {**_index_config(tmp_path / "files.zip"), "config_file": "configs/x.yaml"}

    pipeline.answer_question("질문", None, config)

    record = json.loads(log_path.read_text(encoding="utf-8"))
    assert record["config_file"] == "configs/x.yaml"
    assert record["selected_files"] == ["a.hwp"]
    assert record["settings"]["retrieval"] == {"top_k": 5}


# ---------- 평가 실행 ----------


def test_evaluation_run_uses_config_dataset_and_pipeline(tmp_path, monkeypatch):
    dataset = tmp_path / "eval.jsonl"
    rows = [
        {"question_id": "Q1", "question": "질문1", "answer": "답1", "turn": "단일"},
        {
            "question_id": "Q2",
            "question": "그건?",
            "answer": "답2",
            "turn": "다중 턴 (Q1)",
        },
    ]
    dataset.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8"
    )
    eval_yaml = _write(
        tmp_path / "evaluation.yaml",
        f"base: {ROOT / 'configs' / 'evaluation.yaml'}\n"
        f"evaluation: {{dataset_path: {dataset}, output_dir: {tmp_path / 'out'}}}\n",
    )
    real_load = evaluation_run.load_evaluation_config
    monkeypatch.setattr(
        evaluation_run, "load_evaluation_config", lambda: real_load(eval_yaml)
    )
    seen = {}
    monkeypatch.setattr(evaluation_run, "prepare_index", lambda cfg: "store")

    def fake_answer(question, store, cfg, *, history=None):
        seen["config"] = cfg
        seen.setdefault("history", []).append(history)
        return {"answer": "생성", "sources": ["a.hwp, 1쪽"]}

    monkeypatch.setattr(evaluation_run, "answer_question", fake_answer)

    evaluation_run.main([])

    expected = real_load()
    for name in RAG_SECTIONS:
        assert seen["config"][name] == expected[name]
    assert (
        seen["config"]["data"]["selected_files"] == expected["data"]["selected_files"]
    )
    [output] = list((tmp_path / "out").glob("evaluation_*.jsonl"))
    results = [
        json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()
    ]
    assert [r["status"] for r in results] == ["completed", "completed"]
    assert seen["history"] == [None, ("질문1", "생성")]
