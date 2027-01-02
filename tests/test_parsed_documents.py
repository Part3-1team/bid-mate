"""파싱 결과 DB(sqlite)를 파이프라인 입력으로 읽는지 확인합니다. API를 호출하지 않습니다."""

import hashlib
import json
import sqlite3
from contextlib import closing

import pytest
import yaml

from bid_mate import pipeline
from bid_mate.config import ROOT, load_config
from bid_mate.generation.context import source_label
from bid_mate.preprocessing.parsed import display_name, load_parsed_documents
from bid_mate.preprocessing.store import save_document
from bid_mate.retrieval import index as index_module

HWP_NAME = "가나_사업.hwp"
# ZIP의 UTF-8 표시 비트가 빠져 cp437로 저장된 이름 (실제 HWP v2 DB와 같은 형태)
BROKEN_HWP_NAME = HWP_NAME.encode("utf-8").decode("cp437")
PDF_NAME = "다라_사업.pdf"


def _store_db(path, documents):
    """팀 공통 형식(store.py) DB를 만듭니다. documents: (이름, 상태, 본문 목록)."""
    for name, status, texts in documents:
        info = {
            "document_id": name,
            "source_sha256": "0",
            "parser": "test",
            "parser_version": "1",
            "settings": {},
            "status": status,
            "message": "",
        }
        units = [
            {"location_type": "section", "location": i, "text": text}
            for i, text in enumerate(texts, 1)
        ]
        save_document(path, info, {"units": units, "images": []})
    return path


def _pdf15_db(path, filename, pages):
    """PDF 15차 형식 DB를 만듭니다. pages: 쪽 순서대로 gfm 본문."""
    output = {
        "document_key": "key",
        "filename": filename,
        "pages": [{"page": i, "gfm": text} for i, text in enumerate(pages, 1)],
    }
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE documents (document_key TEXT PRIMARY KEY, filename TEXT, "
            "source_sha256 TEXT, baseline_run_key TEXT, method_version TEXT, "
            "output_json TEXT)"
        )
        db.execute(
            "INSERT INTO documents VALUES ('key', ?, '0', 'run', 'v', ?)",
            (filename, json.dumps(output, ensure_ascii=False)),
        )
    return path


@pytest.fixture
def dbs(tmp_path):
    hwp = _store_db(
        tmp_path / "hwp.sqlite",
        [(BROKEN_HWP_NAME, "success", ["첫 구역", "  ", "둘째 구역"])],
    )
    pdf = _pdf15_db(tmp_path / "pdf.sqlite", PDF_NAME, ["1쪽 본문", "", "3쪽 본문"])
    return [hwp, pdf]


def test_display_name_restores_cp437_and_keeps_normal_names():
    assert display_name(BROKEN_HWP_NAME) == HWP_NAME
    assert display_name(PDF_NAME) == PDF_NAME


def test_reads_both_formats_with_fixed_names_and_locations(dbs):
    documents = load_parsed_documents(dbs)

    assert [(d["document_id"], d["text"], d["metadata"]) for d in documents] == [
        (HWP_NAME, "첫 구역", {"source": HWP_NAME, "section": 1}),
        (HWP_NAME, "둘째 구역", {"source": HWP_NAME, "section": 3}),
        # PDF 15차의 쪽 번호(1부터)를 기존 page(0부터)로 바꿉니다. 빈 쪽은 뺍니다.
        (PDF_NAME, "1쪽 본문", {"source": PDF_NAME, "page": 0}),
        (PDF_NAME, "3쪽 본문", {"source": PDF_NAME, "page": 2}),
    ]


def test_selected_files_filter_and_missing_file_error(dbs):
    documents = load_parsed_documents(dbs, [PDF_NAME])
    assert {d["document_id"] for d in documents} == {PDF_NAME}

    with pytest.raises(FileNotFoundError, match="없는_사업.hwp"):
        load_parsed_documents(dbs, ["없는_사업.hwp"])


def test_failed_documents_are_skipped(tmp_path):
    db = _store_db(
        tmp_path / "hwp.sqlite",
        [("a.hwp", "failed", ["실패 본문"]), ("b.hwp", "partial", ["일부 본문"])],
    )
    assert [d["document_id"] for d in load_parsed_documents([db])] == ["b.hwp"]


def test_missing_db_and_duplicate_documents_are_errors(tmp_path, dbs):
    with pytest.raises(FileNotFoundError, match="팀 드라이브"):
        load_parsed_documents([tmp_path / "없음.sqlite"])

    copy = _pdf15_db(tmp_path / "copy.sqlite", PDF_NAME, ["다른 본문"])
    with pytest.raises(ValueError, match="두 DB"):
        load_parsed_documents([*dbs, copy])


def test_unknown_db_format_is_error(tmp_path):
    db = tmp_path / "other.sqlite"
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE other (x TEXT)")
    with pytest.raises(ValueError, match="형식"):
        load_parsed_documents([db])


@pytest.fixture
def default_dbs(dbs, monkeypatch):
    def database_for(name):
        return dbs[0] if name.endswith(".hwp") else dbs[1]

    monkeypatch.setattr(index_module, "database_for", database_for)
    return dbs


def test_pipeline_reads_default_and_explicit_parsed_dbs(default_dbs):
    dbs = default_dbs
    docs = pipeline.load_documents({"data": {}})
    assert {d["document_id"] for d in docs} == {HWP_NAME, PDF_NAME}
    config = {"data": {"parsed_dbs": dbs, "selected_files": [HWP_NAME]}}
    assert {d["document_id"] for d in pipeline.load_documents(config)} == {HWP_NAME}


def test_missing_default_db_stops_before_embedding(tmp_path, monkeypatch):
    monkeypatch.setattr(
        index_module, "database_for", lambda name: tmp_path / f"{name}.sqlite"
    )
    with pytest.raises(FileNotFoundError, match="document.hwp.sqlite"):
        pipeline.prepare_index({"data": {"zip_path": tmp_path / "files.zip"}})


def test_index_dir_changes_with_parsed_db(tmp_path, default_dbs, monkeypatch):
    dbs = default_dbs
    monkeypatch.setattr(index_module, "ROOT", tmp_path)
    zip_path = tmp_path / "files.zip"
    zip_path.write_bytes(b"zip")

    def config(**data):
        return {
            "data": {"zip_path": zip_path, **data},
            "chunking": {"chunk_size": 500, "chunk_overlap": 100},
            "embedding": {"provider": "openai", "model": "m"},
        }

    default_dir = index_module.get_index_dir(config())
    from_db = index_module.get_index_dir(config(parsed_dbs=dbs))
    assert from_db == default_dir
    zip_path.write_bytes(b"changed zip")
    assert index_module.get_index_dir(config()) == default_dir
    assert index_module.get_index_dir(config(parsed_dbs=[dbs[0]])) != from_db

    _store_db(dbs[0], [("c.hwp", "success", ["새 문서"])])
    assert index_module.get_index_dir(config(parsed_dbs=dbs)) != from_db


def test_source_label_reads_hwp_section():
    hit = {"metadata": {"source": HWP_NAME, "section": 2}}
    assert source_label(hit) == f"{HWP_NAME}, HWP 2번째 구역"
    # 평가의 source_recall은 "파일명,"으로 비교하므로 파일명 앞부분이 그대로여야 합니다.
    assert source_label(hit).startswith(HWP_NAME + ",")


def test_v2_parsed_config_resolves_db_paths():
    config = load_config(ROOT / "configs/experiments/v2_parsed.yaml")

    assert config["data"]["parsed_dbs"] == [
        ROOT / "data/processed/parsing/parsed_hwp_96_v2.sqlite",
        ROOT / "data/processed/parsing/parsed_pdf_4.sqlite",
    ]
    # 문서 목록·청킹·검색 설정은 evaluation.yaml과 같습니다.
    evaluation = load_config(ROOT / "configs/evaluation.yaml")
    for name in ("chunking", "embedding", "retrieval", "generation", "evaluation"):
        assert config[name] == evaluation[name]
    assert config["data"]["selected_files"] == evaluation["data"]["selected_files"]


@pytest.mark.parametrize("value", [[], "a.sqlite", [""], [1]])
def test_invalid_parsed_dbs_setting_is_error(tmp_path, value):
    path = tmp_path / "bad.yaml"
    config = yaml.safe_load(
        (ROOT / "configs/baseline.yaml").read_text(encoding="utf-8")
    )
    config["data"]["parsed_dbs"] = value
    path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")

    with pytest.raises(ValueError, match="parsed_dbs"):
        load_config(path)


@pytest.mark.parametrize("broken", [True, False])
def test_pdf_failure_skips_only_failed_source(tmp_path, monkeypatch, broken):
    from bid_mate.preprocessing import build

    path = _pdf15_db(tmp_path / "pdf.sqlite", "bad.pdf", ["이전 본문"])
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "INSERT INTO documents SELECT 'other', 'good.pdf', '1', 'run', 'v', "
            "output_json FROM documents"
        )
        db.execute(
            "UPDATE documents SET source_sha256=? WHERE document_key='key'",
            (hashlib.sha256(b"bad").hexdigest(),),
        )

    def fail(data, name):
        if broken:
            raise ValueError("손상된 PDF")
        empty = {"text": "", "rows": []}
        return {
            "units": [],
            "images": [],
            "warnings": ["본문 없음"],
            "pages": [{"page": 1, "A": empty, "B": empty, "ocr": []}],
            "selected": None,
        }

    monkeypatch.setattr(build, "parse_document", fail)
    result = build.parse_and_store(b"bad", "bad.pdf", path)
    assert result["save_status"] == "failed"
    docs = load_parsed_documents([path], ["bad.pdf", "good.pdf"])
    assert [d["document_id"] for d in docs] == ["good.pdf"]
    with pytest.raises(FileNotFoundError, match="typo.pdf"):
        load_parsed_documents([path], ["good.pdf", "typo.pdf"])
