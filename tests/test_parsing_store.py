"""파싱 결과의 저장·읽기를 확인합니다. 외부 API를 호출하지 않습니다."""

from bid_mate.preprocessing import build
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
