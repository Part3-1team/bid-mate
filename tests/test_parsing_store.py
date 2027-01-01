"""파싱 결과의 저장·읽기를 확인합니다. 외부 API를 호출하지 않습니다."""

import hashlib
from zipfile import ZipFile

from bid_mate.preprocessing import build
from bid_mate.preprocessing.parsed import load_parsed_documents
from bid_mate.preprocessing.store import load_documents, save_document

INFO = {
    "document_id": "a.hwp",
    "source_sha256": "0",
    "parser": "test",
    "parser_version": "1",
    "settings": {},
    "status": "success",
    "message": "",
}


def _parsed(text):
    unit = {"location_type": "section", "location": 1, "text": text}
    return {"units": [unit], "images": [], "warnings": []}


def test_save_replaces_and_load_returns_chunking_input(tmp_path):
    db = tmp_path / "parsed.sqlite"
    save_document(db, INFO, _parsed("이전"))
    save_document(db, INFO, _parsed("최신"))

    assert load_documents(db) == [
        {
            "document_id": "a.hwp",
            "text": "최신",
            "metadata": {"source": "a.hwp", "section": 1},
        }
    ]


def test_broken_file_is_recorded_as_failed(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"not a pdf")

    assert build.build_document(path, tmp_path / "parsed.sqlite") == "failed"


class ParserPanic(BaseException):
    """rhwp가 Exception 계층 밖으로 보내는 오류를 재현한다."""


def test_failed_hwp_is_searchable_after_retry(tmp_path, monkeypatch):
    path = tmp_path / "retry.hwp"
    path.write_bytes(b"same source")
    db = tmp_path / "parsed.sqlite"

    def panic(data, name):
        raise ParserPanic("rhwp panic")

    monkeypatch.setattr(build, "parse_document", panic)
    assert build.build_document(path, db) == "failed"
    monkeypatch.setattr(
        build, "parse_document", lambda data, name: _parsed("복구된 본문")
    )
    build.build_document(path, db)
    docs = load_parsed_documents([db])
    assert [(d["document_id"], d["text"]) for d in docs] == [(path.name, "복구된 본문")]


def test_new_hwp_with_warning_is_searchable(tmp_path):
    db = tmp_path / "parsed.sqlite"
    result = _parsed("보존한 본문")
    result["warnings"].append("스타일 이름 보완")
    assert build.store_result(db, b"hwp", "a.hwp", result) == "partial"
    assert [d["text"] for d in load_parsed_documents([db])] == ["보존한 본문"]


def test_duplicate_save_keeps_database_hash(tmp_path):
    db = tmp_path / "parsed.sqlite"
    result = _parsed("같은 본문")
    build.store_result(db, b"hwp", "a.hwp", result)
    before = hashlib.sha256(db.read_bytes()).digest()
    build.store_result(db, b"hwp", "a.hwp", result)
    assert result["save_status"] == "중복"
    assert hashlib.sha256(db.read_bytes()).digest() == before


def test_zip_continues_after_parser_panic_and_save_error(tmp_path, monkeypatch):
    db = tmp_path / "parsed.sqlite"
    archive = tmp_path / "files.zip"
    with ZipFile(archive, "w") as files:
        files.writestr("broken.hwp", b"broken")
        files.writestr("a.hwp", b"other source")
        files.writestr("next.hwp", b"next")

    def parse(data, name):
        if name == "broken.hwp":
            raise ParserPanic("rhwp panic")
        return _parsed(name)

    build.store_result(db, b"original", "a.hwp", _parsed("기존 본문"))
    monkeypatch.setattr(build, "database_for", lambda name: db)
    monkeypatch.setattr(build, "parse_document", parse)
    results = dict(build.process_zip(archive))
    assert results["broken.hwp"].startswith("보류:")
    assert results["a.hwp"].startswith("보류:")
    assert results["next.hwp"].startswith("검색 채택")
    assert {d["text"] for d in load_parsed_documents([db])} == {"기존 본문", "next.hwp"}
