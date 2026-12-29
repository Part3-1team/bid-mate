"""파싱 결과 조회, 원본 확인과 재실험 안전장치를 확인합니다."""

import hashlib
from zipfile import ZipFile

import pytest

from bid_mate.preprocessing import inspection
from bid_mate.preprocessing.store import save_document


def test_read_and_compare_results(tmp_path):
    db = tmp_path / "parsed.sqlite"
    info = {
        "document_id": "sample.hwp",
        "source_sha256": "source-hash",
        "parser": "test",
        "parser_version": "1",
        "settings": {},
        "status": "partial",
        "message": "warning",
    }
    parsed = {
        "units": [{"location_type": "section", "location": 1, "text": "본문"}],
        "images": [],
    }
    save_document(db, info, parsed)

    document = inspection.read_document(db, "sample.hwp")
    assert inspection.list_documents(db)[0]["status"] == "partial"
    assert document["units"][0][2] == "본문"
    assert inspection.compare_documents(document, document)["본문 동일"] is True
    with pytest.raises(ValueError, match="해시"):
        inspection.compare_documents(document, {**document, "sha256": "other"})


def test_original_must_match_hash_and_existing_db_is_preserved(tmp_path):
    source = b"HWP source"
    archive = tmp_path / "source.zip"
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("files/sample.hwp", source)
    document = {
        "document_id": "sample.hwp",
        "sha256": hashlib.sha256(source).hexdigest(),
    }
    assert inspection.read_original(archive, document) == ("sample.hwp", source)
    with pytest.raises(ValueError, match="0개"):
        inspection.read_original(archive, {**document, "sha256": "wrong"})

    output = tmp_path / "existing.sqlite"
    output.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        inspection.reparse_document(archive, document, output)
    assert output.read_bytes() == b"existing"
