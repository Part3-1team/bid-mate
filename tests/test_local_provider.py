"""GPU·모델 다운로드 없이 로컬 provider 연결을 확인합니다."""

import json
import sys

import pytest

from bid_mate.config import ROOT, load_config
from bid_mate.embedding.openai import create_embeddings
from bid_mate.evaluation import run as evaluation_run
from bid_mate.generation.openai import _create_llm

LOCAL_CONFIG = ROOT / "configs" / "experiments" / "local_a.yaml"


def test_local_config_changes_only_embedding_and_generation() -> None:
    local = load_config(LOCAL_CONFIG)
    evaluation = evaluation_run.load_evaluation_config()

    for name in ("data", "chunking", "retrieval"):
        assert local[name] == evaluation[name]
    assert local["embedding"]["provider"] == "local"
    assert local["generation"]["provider"] == "local"


def test_local_llm_uses_local_server_without_real_key(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "real-key")
    llm = _create_llm(load_config(LOCAL_CONFIG)["generation"])

    assert llm.openai_api_base == "http://localhost:8000/v1"
    assert llm.openai_api_key.get_secret_value() == "EMPTY"
    assert llm.reasoning_effort is None
    assert llm.extra_body == {"chat_template_kwargs": {"enable_thinking": False}}
    assert (llm.temperature, llm.seed, llm.max_tokens) == (0, 42, 4096)


def test_openai_llm_keeps_existing_options(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    llm = _create_llm(load_config()["generation"])

    assert llm.reasoning_effort == "none"
    assert llm.extra_body is None
    assert llm.openai_api_key.get_secret_value() == "test-key"


def test_missing_local_package_explains_how_to_install(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    with pytest.raises(ValueError, match="--group local"):
        create_embeddings({"embedding": {"provider": "local", "model": "m"}})


@pytest.mark.parametrize("create", [create_embeddings, lambda c: _create_llm(c["x"])])
def test_unknown_provider_is_rejected(create) -> None:
    section = {"provider": "other", "model": "m"}
    with pytest.raises(ValueError, match="지원하지 않는 provider"):
        create({"embedding": section, "x": section})


def test_evaluation_config_and_dataset_options(tmp_path, monkeypatch) -> None:
    dataset = tmp_path / "eval.jsonl"
    dataset.write_text(
        "\n".join(
            json.dumps(
                {"question_id": f"Q{n}", "question": "q", "answer": "a", "turn": "단일"}
            )
            for n in range(2)
        ),
        encoding="utf-8",
    )
    paths = []
    asked = []

    def fake_load(path):
        paths.append(path)
        return {
            "config_file": "local.yaml",
            "logging": {"save_results": False},
            "evaluation": {"dataset_path": tmp_path / "other", "output_dir": tmp_path},
        }

    def fake_answer(question, store, config, **kwargs):
        asked.append(question)
        return {"answer": "답", "sources": []}

    monkeypatch.setattr(evaluation_run, "load_evaluation_config", fake_load)
    monkeypatch.setattr(evaluation_run, "prepare_index", lambda config: "store")
    monkeypatch.setattr(evaluation_run, "answer_question", fake_answer)

    evaluation_run.main(["--config", str(LOCAL_CONFIG), "--dataset", str(dataset)])

    assert paths == [LOCAL_CONFIG]
    assert len(asked) == 2
