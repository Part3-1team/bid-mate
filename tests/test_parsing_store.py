"""파싱 결과의 저장·읽기를 확인합니다. 외부 API를 호출하지 않습니다."""

import hashlib
import json
import sqlite3

import pytest

from bid_mate.preprocessing import build
from bid_mate.preprocessing.store import (
    load_documents,
    load_image_page_links,
    save_document,
    save_image_page_links,
    save_image_page_links_batch,
)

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


def _page_link_fixture():
    content = b"image bytes"
    digest = hashlib.sha256(content).hexdigest()
    parsed = _parsed("본문")
    parsed["images"] = [
        {"name": name, "mime_type": "image/png", "sha256": digest, "data": content}
        for name in ("a.png", "b.png")
    ]
    result = {
        "source_sha256": INFO["source_sha256"],
        "page_basis": "rhwp SVG 렌더링 기준, 1부터 시작",
        "renderer_version": "test",
        "total_pages": 4,
        "requested_pages": 4,
        "requested_page_numbers": [1, 2, 3, 4],
        "repaired_style_names": 0,
        "asset_count": 2,
        "asset_manifest": [
            {"name": "a.png", "sha256": digest},
            {"name": "b.png", "sha256": digest},
        ],
        "occurrences": [
            {
                "page": 1,
                "image_number": 1,
                "rendered_mime": "image/png",
                "status": "단일 후보",
                "method": "바이트 해시",
                "reason": None,
                "candidates": ["a.png"],
            },
            {
                "page": 2,
                "image_number": 1,
                "rendered_mime": "image/png",
                "status": "다중 후보",
                "method": "픽셀 해시",
                "reason": None,
                "candidates": ["a.png", "b.png"],
            },
            {
                "page": 3,
                "image_number": 1,
                "rendered_mime": "image/svg+xml",
                "status": "미연결",
                "method": None,
                "reason": "일치 후보 없음",
                "candidates": [],
            },
        ],
        "failed_pages": [{"page": 4, "error_type": "ValueError"}],
    }
    return parsed, result


def test_page_links_round_trip_and_old_db_read_does_not_modify(tmp_path):
    db = tmp_path / "parsed.sqlite"
    parsed, result = _page_link_fixture()
    save_document(db, INFO, parsed)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    assert load_image_page_links(db, "a.hwp") == []
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before

    run_id = save_image_page_links(db, "a.hwp", result)
    rows = load_image_page_links(db, "a.hwp")
    assert len(rows) == 1 and rows[0]["run_id"] == run_id
    assert rows[0]["stale"] is False
    assert rows[0]["occurrences"] == result["occurrences"]
    assert rows[0]["failed_pages"] == result["failed_pages"]
    assert rows[0]["requested_page_numbers"] == [1, 2, 3, 4]
    assert rows[0]["asset_manifest"] == result["asset_manifest"]
    assert load_documents(db)[0]["text"] == "본문"
    with sqlite3.connect(db) as connection:
        assert connection.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 2
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_reparsing_marks_only_the_replaced_documents_links_stale(tmp_path):
    db = tmp_path / "parsed.sqlite"
    parsed, result = _page_link_fixture()
    save_document(db, INFO, parsed)
    save_document(db, {**INFO, "document_id": "b.hwp"}, parsed)
    save_image_page_links(db, "a.hwp", result)
    save_image_page_links(db, "b.hwp", result)

    save_document(db, INFO, _parsed("새 본문"))

    assert load_image_page_links(db, "a.hwp")[0]["stale"] is True
    assert load_image_page_links(db, "b.hwp")[0]["stale"] is False
    assert load_documents(db)[0]["text"] == "새 본문"


def test_invalid_links_rollback_schema_and_never_create_missing_db(tmp_path):
    db = tmp_path / "parsed.sqlite"
    parsed, result = _page_link_fixture()
    save_document(db, INFO, parsed)
    bad = {**result, "source_sha256": "different"}
    with pytest.raises(ValueError, match="해시"):
        save_image_page_links(db, "a.hwp", bad)
    with sqlite3.connect(db) as connection:
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE name = 'image_page_runs'"
            ).fetchone()[0]
            == 0
        )
    assert load_documents(db)[0]["text"] == "본문"
    missing = tmp_path / "missing.sqlite"
    with pytest.raises(sqlite3.OperationalError):
        save_image_page_links(missing, "a.hwp", result)
    assert not missing.exists()


def test_page_links_mark_changed_source_image_stale(tmp_path):
    db = tmp_path / "parsed.sqlite"
    parsed, result = _page_link_fixture()
    save_document(db, INFO, parsed)
    save_image_page_links(db, "a.hwp", result)
    with sqlite3.connect(db) as connection:
        connection.execute(
            "UPDATE images SET data = ? WHERE name = ?", (b"damaged", "a.png")
        )
    assert load_image_page_links(db, "a.hwp")[0]["stale"] is True


def test_batch_failure_rolls_back_all_documents(tmp_path):
    db = tmp_path / "parsed.sqlite"
    parsed, result = _page_link_fixture()
    save_document(db, INFO, parsed)
    save_document(db, {**INFO, "document_id": "b.hwp"}, parsed)
    invalid = {**result, "source_sha256": "wrong"}

    with pytest.raises(ValueError, match="해시"):
        save_image_page_links_batch(db, [("a.hwp", result), ("b.hwp", invalid)])

    assert load_image_page_links(db, "a.hwp") == []
    assert load_image_page_links(db, "b.hwp") == []
    with sqlite3.connect(db) as connection:
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE name = 'image_page_runs'"
            ).fetchone()[0]
            == 0
        )

    save_image_page_links(db, "a.hwp", result)
    with pytest.raises(ValueError, match="해시"):
        save_image_page_links_batch(db, [("a.hwp", result), ("b.hwp", invalid)])
    assert len(load_image_page_links(db, "a.hwp")) == 1
    assert load_image_page_links(db, "b.hwp") == []


def test_partial_page_selection_is_persisted_and_validated(tmp_path):
    db = tmp_path / "parsed.sqlite"
    parsed, result = _page_link_fixture()
    save_document(db, INFO, parsed)
    partial = {
        **result,
        "requested_pages": 2,
        "requested_page_numbers": [1, 3],
        "occurrences": [result["occurrences"][0], result["occurrences"][2]],
        "failed_pages": [],
    }
    save_image_page_links(db, "a.hwp", partial)
    assert load_image_page_links(db, "a.hwp")[0]["requested_page_numbers"] == [1, 3]
    with pytest.raises(ValueError, match="페이지"):
        save_image_page_links(
            db, "a.hwp", {**partial, "requested_page_numbers": [1, 2]}
        )


def test_legacy_page_run_without_requested_numbers_is_readable(tmp_path):
    db = tmp_path / "parsed.sqlite"
    parsed, result = _page_link_fixture()
    save_document(db, INFO, parsed)
    run_id = save_image_page_links(db, "a.hwp", result)
    with sqlite3.connect(db) as connection:
        connection.execute(
            "UPDATE image_page_runs SET failed_pages_json = ? WHERE run_id = ?",
            (json.dumps(result["failed_pages"]), run_id),
        )
    loaded = load_image_page_links(db, "a.hwp")[0]
    assert loaded["failed_pages"] == result["failed_pages"]
    assert loaded["requested_page_numbers"] is None
