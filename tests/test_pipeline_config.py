"""API 호출 없이 설정·CLI·인덱스 재사용·평가 연결을 확인합니다."""

import importlib.util
import json
import sqlite3
from contextlib import closing

import pytest
import yaml
from langchain_core.embeddings import DeterministicFakeEmbedding

from bid_mate import pipeline
from bid_mate.config import ROOT, display_path, load_config
from bid_mate.evaluation import run as evaluation_run
from bid_mate.preprocessing.store import save_document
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


def test_display_path_hides_absolute_location(tmp_path):
    assert display_path(ROOT / "outputs" / "runs" / "a.jsonl") == "outputs/runs/a.jsonl"
    # 저장소 밖의 파일은 사용자 이름이 드러나지 않게 이름만 남깁니다.
    assert display_path(tmp_path / "outside.jsonl") == "outside.jsonl"
    assert display_path("data/raw/files.zip") == "data/raw/files.zip"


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


def test_cli_reuses_one_run_file_for_multiple_questions(tmp_path, monkeypatch):
    cli = _load_cli()
    path = tmp_path / "run_01.jsonl"
    paths = []
    monkeypatch.setattr(cli, "load_config", lambda: {"logging": {"save_results": True}})
    monkeypatch.setattr(cli, "prepare_index", lambda config: "store")
    monkeypatch.setattr(cli, "create_run_file", lambda: path)

    def fake_answer(question, store, config, *, run_path):
        paths.append(run_path)
        return {"answer": "답변", "sources": []}

    monkeypatch.setattr(cli, "answer_question", fake_answer)
    inputs = iter(["첫 질문", "둘째 질문", "exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    cli.main()

    assert paths == [path, path]


# ---------- 인덱스 생성·재사용 ----------


def _index_config(zip_path, **chunking):
    db = zip_path.with_suffix(".sqlite")
    if not db.exists():
        info = {
            "document_id": "a.hwp",
            "source_sha256": "0",
            "parser": "test",
            "parser_version": "1",
            "settings": {},
            "status": "success",
            "message": "",
        }
        unit = {"location_type": "section", "location": 1, "text": "가" * 30}
        save_document(db, info, {"units": [unit], "images": []})
    return {
        "data": {"zip_path": zip_path, "selected_files": ["a.hwp"], "parsed_dbs": [db]},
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
    assert index_module.get_index_dir(config) == first
    with closing(sqlite3.connect(config["data"]["parsed_dbs"][0])) as conn, conn:
        conn.execute("UPDATE units SET text = ?", ("변경된 본문",))
    assert index_module.get_index_dir(_index_config(zip_path)) != first


def test_prepare_index_builds_once_then_reuses(tmp_path, monkeypatch):
    monkeypatch.setattr(index_module, "ROOT", tmp_path)
    zip_path = tmp_path / "files.zip"
    zip_path.write_bytes(b"zip")
    config = _index_config(zip_path)
    parsed = []

    load = pipeline.load_parsed_documents

    def record_load(paths, selected):
        parsed.append(paths)
        return load(paths, selected)

    monkeypatch.setattr(pipeline, "load_parsed_documents", record_load)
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
    monkeypatch.setattr(pipeline, "create_run_file", lambda: log_path)
    hit = {"chunk_id": "a.hwp__0001", "score": -0.5}
    monkeypatch.setattr(pipeline, "retrieve_documents", lambda q, s, c: {"hits": [hit]})
    monkeypatch.setattr(
        pipeline,
        "generate_answer",
        lambda q, h, c: {"answer": "답", "sources": [], "usage": {}, "seconds": 0.1},
    )
    config = {
        **_index_config(tmp_path / "files.zip"),
        "config_file": "configs/x.yaml",
        "logging": {"save_results": True},
    }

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
        "logging: {save_results: true}\n"
        f"evaluation: {{dataset_path: {dataset}, output_dir: {tmp_path / 'out'}}}\n",
    )
    real_load = evaluation_run.load_evaluation_config
    monkeypatch.setattr(
        evaluation_run, "load_evaluation_config", lambda: real_load(eval_yaml)
    )
    seen = {}
    monkeypatch.setattr(evaluation_run, "prepare_index", lambda cfg: "store")
    monkeypatch.setattr(evaluation_run, "_resume_fingerprint", lambda *args: "test")

    def fake_answer(
        question, store, cfg, *, history=None, include_details=False, record=True
    ):
        seen["config"] = cfg
        seen.setdefault("history", []).append(history)
        assert include_details is True
        return {
            "answer": "생성",
            "sources": ["a.hwp, 1쪽"],
            "contexts": ["검색 청크"],
            "ranked_sources": ["a.hwp"],
            "latency": 1.2,
            "seconds": 0.5,
            "usage": {"input_tokens": 10},
        }

    monkeypatch.setattr(evaluation_run, "answer_question", fake_answer)

    evaluation_run.main([])

    expected = real_load()
    for name in RAG_SECTIONS:
        assert seen["config"][name] == expected[name]
    assert (
        seen["config"]["data"]["selected_files"] == expected["data"]["selected_files"]
    )
    [output] = list((tmp_path / "out" / "runs").glob("*/run_*.jsonl"))
    results = [
        json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()
    ]
    assert [r["status"] for r in results] == ["completed", "completed"]
    assert results[0]["contexts"] == ["검색 청크"]
    assert results[0]["usage"] == {"input_tokens": 10}
    assert results[0]["settings"]["retrieval"] == expected["retrieval"]
    assert results[0]["dataset"]["name"] == dataset.name
    assert len(results[0]["dataset"]["sha256"]) == 64
    assert seen["history"] == [None, ("질문1", "생성")]


def test_run_log_is_not_saved_by_default(tmp_path, monkeypatch):
    log_path = tmp_path / "runs.jsonl"
    monkeypatch.setattr(pipeline, "create_run_file", lambda: log_path)
    monkeypatch.setattr(
        pipeline,
        "retrieve_documents",
        lambda q, s, c: {"hits": []},
    )
    monkeypatch.setattr(
        pipeline,
        "generate_answer",
        lambda q, h, c: {
            "answer": "답",
            "sources": [],
            "usage": {},
            "seconds": 0.1,
        },
    )
    config = _index_config(tmp_path / "files.zip")

    pipeline.answer_question("질문", None, config)

    assert not log_path.exists()


def test_evaluation_result_is_not_saved_when_disabled(tmp_path, monkeypatch):
    dataset = tmp_path / "eval.jsonl"
    dataset.write_text(
        json.dumps(
            {
                "question_id": "Q1",
                "question": "질문",
                "answer": "모범 답안",
                "turn": "단일",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output_dir = tmp_path / "out"
    config = {
        "config_file": "configs/evaluation.yaml",
        "logging": {"save_results": False},
        "evaluation": {
            "dataset_path": dataset,
            "output_dir": output_dir,
        },
    }
    monkeypatch.setattr(evaluation_run, "load_evaluation_config", lambda: config)
    monkeypatch.setattr(evaluation_run, "prepare_index", lambda cfg: "store")
    monkeypatch.setattr(
        evaluation_run,
        "answer_question",
        lambda question, store, cfg, **kwargs: {"answer": "답", "sources": []},
    )

    evaluation_run.main([])

    assert not output_dir.exists()


def test_invalid_save_setting_fails_before_search(tmp_path, monkeypatch):
    def unexpected_search(*args, **kwargs):
        raise AssertionError("설정 검증 전에 검색이 실행됐습니다.")

    monkeypatch.setattr(pipeline, "retrieve_documents", unexpected_search)

    config = {
        **_index_config(tmp_path / "files.zip"),
        "logging": {"save_results": "true"},
    }

    with pytest.raises(ValueError, match="true 또는 false"):
        pipeline.answer_question("질문", None, config)


def test_disabled_logging_does_not_change_existing_file(tmp_path, monkeypatch):
    log_path = tmp_path / "runs.jsonl"
    log_path.write_text("existing\n", encoding="utf-8")
    monkeypatch.setattr(pipeline, "create_run_file", lambda: log_path)
    monkeypatch.setattr(pipeline, "retrieve_documents", lambda q, s, c: {"hits": []})
    monkeypatch.setattr(
        pipeline,
        "generate_answer",
        lambda q, h, c: {"answer": "답", "sources": [], "usage": {}, "seconds": 0.1},
    )
    config = {
        **_index_config(tmp_path / "files.zip"),
        "logging": {"save_results": False},
    }

    pipeline.answer_question("질문", None, config)

    assert log_path.read_text(encoding="utf-8") == "existing\n"


def test_evaluation_rejects_invalid_save_setting_before_index(monkeypatch):
    monkeypatch.setattr(
        evaluation_run,
        "load_evaluation_config",
        lambda: {"logging": {"save_results": "true"}},
    )
    monkeypatch.setattr(
        evaluation_run,
        "prepare_index",
        lambda config: pytest.fail("설정 검증 전에 인덱스 준비가 실행됐습니다."),
    )

    with pytest.raises(ValueError, match="true 또는 false"):
        evaluation_run.main([])


def test_evaluation_records_failure_before_stopping(tmp_path, monkeypatch):
    dataset = tmp_path / "eval.jsonl"
    dataset.write_text(
        json.dumps(
            {"question_id": "Q1", "question": "질문", "answer": "답", "turn": "단일"}
        ),
        encoding="utf-8",
    )
    config = {
        "config_file": "evaluation.yaml",
        "logging": {"save_results": True},
        "evaluation": {"dataset_path": dataset, "output_dir": tmp_path},
    }
    monkeypatch.setattr(evaluation_run, "load_evaluation_config", lambda: config)
    monkeypatch.setattr(evaluation_run, "prepare_index", lambda cfg: "store")
    monkeypatch.setattr(evaluation_run, "_resume_fingerprint", lambda *args: "test")

    def fail(*args, **kwargs):
        raise RuntimeError("민감할 수 있는 상세 오류")

    monkeypatch.setattr(evaluation_run, "answer_question", fail)
    with pytest.raises(RuntimeError):
        evaluation_run.main([])

    [output] = (tmp_path / "runs").glob("*/run_*.jsonl")
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "failed"
    assert result["error_type"] == "RuntimeError"
    assert "민감할 수 있는 상세 오류" not in output.read_text(encoding="utf-8")


def test_evaluation_run_accepts_explicit_config(tmp_path, monkeypatch):
    config_path = tmp_path / "evaluation_v2.yaml"
    seen = []

    def capture_config(path):
        seen.append(path)
        raise ValueError("설정 선택 확인")

    monkeypatch.setattr(evaluation_run, "load_evaluation_config", capture_config)
    with pytest.raises(ValueError, match="설정 선택 확인"):
        evaluation_run.main(["--config", str(config_path)])
    assert seen == [config_path]


def test_additional_evaluation_config_excludes_base_documents():
    base = evaluation_run.load_evaluation_config()
    additional = evaluation_run.load_evaluation_config(
        ROOT / "configs" / "evaluation_v2.yaml"
    )
    base_documents = set(base["data"]["selected_files"])
    additional_documents = set(additional["data"]["selected_files"])
    assert len(base_documents) == 10
    assert len(additional_documents) == 90
    assert not base_documents & additional_documents
    assert additional["evaluation"]["dataset_path"] == (
        ROOT / "data/raw/evaluation/evaluation_v2_review_final.jsonl"
    )


def test_v3_uses_shared_parsed_databases_and_saves_results():
    config = evaluation_run.load_evaluation_config(ROOT / "configs/evaluation_v3.yaml")
    assert len(config["data"]["selected_files"]) == 100
    assert [path.name for path in config["data"]["parsed_dbs"]] == [
        "parsed_hwp_96_v2.sqlite",
        "parsed_pdf_4.sqlite",
    ]
    assert config["evaluation"]["dataset_path"] == (
        ROOT / "data/raw/evaluation/answer_review_v3_final.jsonl"
    )
    assert config["logging"]["save_results"] is True
