"""평가 재개 시 서로 다른 데이터와 설정이 섞이지 않는지 확인합니다."""

import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from bid_mate.config import ROOT
from bid_mate.evaluation import run


def make_config(tmp_path):
    dataset = tmp_path / "questions.jsonl"
    dataset.write_text(
        "\n".join(
            json.dumps(row, ensure_ascii=False)
            for row in [
                {
                    "question_id": "Q1",
                    "question": "질문1",
                    "answer": "답1",
                    "turn": "단일",
                },
                {
                    "question_id": "Q2",
                    "question": "질문2",
                    "answer": "답2",
                    "turn": "단일",
                },
            ]
        ),
        encoding="utf-8",
    )
    database = tmp_path / "documents.sqlite"
    with closing(sqlite3.connect(database)) as db:
        db.execute("PRAGMA user_version=1")
    config_path = tmp_path / "eval.yaml"
    settings = {
        "base": str(ROOT / "configs/evaluation.yaml"),
        "data": {"parsed_dbs": [str(database)], "selected_files": ["a.hwp"]},
        "evaluation": {
            "dataset_path": str(dataset),
            "output_dir": str(tmp_path / "out"),
        },
        "logging": {"save_results": True},
    }
    config_path.write_text(json.dumps(settings), encoding="utf-8")
    return config_path, dataset, database, settings


def answer(question, store, config, **kwargs):
    return {
        "answer": "답변",
        "sources": [],
        "contexts": ["본문"],
        "ranked_sources": [],
        "latency": 0.1,
        "seconds": 0.1,
        "usage": {},
    }


def completed_run(tmp_path, monkeypatch):
    config_path, dataset, database, settings = make_config(tmp_path)
    monkeypatch.setattr(run, "prepare_index", lambda config: "fake-store")
    monkeypatch.setattr(run, "answer_question", answer)
    run.main(["--config", str(config_path)])
    [output] = (tmp_path / "out" / "runs").glob("*/run_*.jsonl")
    return config_path, dataset, database, settings, output


def test_resume_reuses_only_matching_completed_rows(tmp_path, monkeypatch):
    config_path, _, _, _, original = completed_run(tmp_path, monkeypatch)
    rows = [
        json.loads(line) for line in original.read_text(encoding="utf-8").splitlines()
    ]
    assert all(row.get("resume_fingerprint") for row in rows)
    previous = tmp_path / "partial.jsonl"
    previous.write_text(json.dumps(rows[0], ensure_ascii=False), encoding="utf-8")
    calls = []

    def record(question, *args, **kwargs):
        calls.append(question)
        return answer(question, *args, **kwargs)

    monkeypatch.setattr(run, "answer_question", record)
    run.main(["--config", str(config_path), "--resume", str(previous)])
    assert calls == ["질문2"]
    outputs = sorted((tmp_path / "out" / "runs").glob("*/run_*.jsonl"))
    resumed = [
        json.loads(line)
        for line in outputs[-1].read_text(encoding="utf-8").splitlines()
    ]
    assert [item["question_id"] for item in resumed] == ["Q1", "Q2"]
    assert resumed[0] == rows[0]


@pytest.mark.parametrize(
    "change",
    [
        "dataset",
        "source",
        "selection",
        "chunk",
        "retrieval",
        "generation",
        "legacy",
        "second_row",
    ],
)
def test_resume_rejects_changed_or_missing_identity_before_index(
    tmp_path, monkeypatch, change
):
    config_path, dataset, database, settings, original = completed_run(
        tmp_path, monkeypatch
    )
    rows = [
        json.loads(line) for line in original.read_text(encoding="utf-8").splitlines()
    ]
    if change == "dataset":
        dataset.write_text(dataset.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    elif change == "source":
        with closing(sqlite3.connect(database)) as db:
            db.execute("PRAGMA user_version=2")
    elif change == "selection":
        settings["data"]["selected_files"] = ["a.hwp", "b.hwp"]
    elif change == "chunk":
        settings["chunking"] = {"chunk_size": 800, "chunk_overlap": 100}
    elif change == "retrieval":
        settings["retrieval"] = {"top_k": 3}
    elif change == "generation":
        settings["generation"] = {"model": "another-model"}
    elif change == "legacy":
        rows[0].pop("resume_fingerprint")
    else:
        rows[1]["resume_fingerprint"] = "other"
    config_path.write_text(json.dumps(settings), encoding="utf-8")
    previous = tmp_path / "previous.jsonl"
    previous.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8"
    )
    monkeypatch.setattr(
        run,
        "prepare_index",
        lambda config: pytest.fail("불일치 결과로 인덱스를 준비했습니다."),
    )
    with pytest.raises(ValueError, match="--resume 결과"):
        run.main(["--config", str(config_path), "--resume", str(previous)])


def test_resume_rejects_duplicate_completed_rows(tmp_path, monkeypatch):
    config_path, _, _, _, original = completed_run(tmp_path, monkeypatch)
    first = original.read_text(encoding="utf-8").splitlines()[0]
    previous = tmp_path / "duplicate.jsonl"
    previous.write_text(first + "\n" + first, encoding="utf-8")
    with pytest.raises(ValueError, match="중복된 완료 문항"):
        run.main(["--config", str(config_path), "--resume", str(previous)])


def test_resume_fingerprint_changes_when_parsed_database_changes(tmp_path):
    config_path, _, _, _ = make_config(tmp_path)
    config = run.load_evaluation_config(config_path)
    database = tmp_path / "parsed.sqlite"
    database.write_bytes(b"parsed-v1")
    config["data"]["parsed_dbs"] = [database]
    first = run._resume_fingerprint(config, "dataset-hash", None)
    database.write_bytes(b"parsed-v2")
    assert run._resume_fingerprint(config, "dataset-hash", None) != first


def test_results_record_code_version_and_index(tmp_path, monkeypatch):
    config_path, _, _, _ = make_config(tmp_path)
    store = SimpleNamespace(index_dir=tmp_path / "abc123")
    monkeypatch.setattr(run, "prepare_index", lambda config: store)
    monkeypatch.setattr(run, "answer_question", answer)
    monkeypatch.setattr(run, "get_code_version", lambda: "1234567-dirty")

    run.main(["--config", str(config_path)])

    [output] = (tmp_path / "out" / "runs").glob("*/run_*.jsonl")
    rows = [json.loads(line) for line in output.read_text("utf-8").splitlines()]
    assert {(row["index"], row["code_version"]) for row in rows} == {
        ("abc123", "1234567-dirty")
    }


def test_code_version_is_none_without_git(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(run.subprocess, "run", missing)

    assert run.get_code_version() is None
