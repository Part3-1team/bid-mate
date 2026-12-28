"""rhwp를 불러올 수 없는 환경(Linux 휠 오류 등)에서의 파싱 모듈 동작을 확인합니다."""

import importlib
import sys
from pathlib import Path

import pytest

PARSE_MODULE = "bid_mate.preprocessing.parse"


@pytest.fixture
def parse_without_rhwp(monkeypatch):
    # sys.modules 값을 None으로 두면 해당 모듈의 import가 ImportError로 실패합니다.
    monkeypatch.setitem(sys.modules, "rhwp", None)
    monkeypatch.delitem(sys.modules, PARSE_MODULE, raising=False)
    return importlib.import_module(PARSE_MODULE)


def test_parse_module_imports_without_rhwp(parse_without_rhwp) -> None:
    assert ".hwp" in parse_without_rhwp.SUPPORTED_SUFFIXES


def test_load_hwp_without_rhwp_raises_clear_error(parse_without_rhwp) -> None:
    with pytest.raises(RuntimeError, match="rhwp를 불러오지 못해"):
        parse_without_rhwp._load_hwp(Path("sample.hwp"))


def test_parsed_sqlite_uses_matching_source_and_section(tmp_path):
    import hashlib
    import sqlite3
    import zipfile

    from bid_mate.preprocessing.parse import parse_documents

    original = b"example-hwp"
    name = "문서.hwp"
    zip_path = tmp_path / "files.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(name, original)
    db_path = tmp_path / "parsed.sqlite"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE documents (document_id TEXT, source_sha256 TEXT, "
            "status TEXT, message TEXT)"
        )
        conn.execute(
            "CREATE TABLE units (document_id TEXT, unit_index INTEGER, "
            "location_type TEXT, location INTEGER, text TEXT)"
        )
        mojibake = name.encode("utf-8").decode("cp437")
        conn.execute(
            "INSERT INTO documents VALUES (?, ?, ?, ?)",
            (mojibake, hashlib.sha256(original).hexdigest(), "success", ""),
        )
        conn.execute(
            "INSERT INTO units VALUES (?, 0, 'section', 2, '본문')", (mojibake,)
        )
    config = {
        "data": {
            "zip_path": zip_path,
            "selected_files": [name],
            "parsed_sqlite_path": db_path,
        }
    }
    docs = parse_documents(config)
    assert docs == [
        {
            "document_id": name,
            "text": "본문",
            "metadata": {"source": name, "location_type": "section", "location": 2},
        }
    ]
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE documents SET source_sha256 = 'mismatch'")
    with pytest.raises(ValueError, match="해시가 다릅니다"):
        parse_documents(config)
