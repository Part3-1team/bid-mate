"""파싱 결과를 SQLite에 저장하고 청킹 입력 형식으로 읽습니다."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from bid_mate.config import ROOT, display_path

DEFAULT_DB = ROOT / "data" / "processed" / "parsing" / "parsed.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    source_sha256 TEXT NOT NULL,
    parser TEXT NOT NULL,
    parser_version TEXT NOT NULL,
    settings_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,  -- success, partial, failed
    message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS units (
    document_id TEXT NOT NULL,
    unit_index INTEGER NOT NULL,
    location_type TEXT NOT NULL,  -- section(HWP), page(PDF)
    location INTEGER NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (document_id, unit_index)
);
CREATE TABLE IF NOT EXISTS images (
    document_id TEXT NOT NULL,
    name TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (document_id, name)
);
"""


def save_document(db_path: Path, info: dict[str, Any], parsed: dict[str, Any]) -> None:
    """문서 하나를 한 번에 저장합니다. 같은 문서가 있으면 바꿉니다."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    document_id = info["document_id"]
    with closing(sqlite3.connect(db_path)) as db, db:
        db.executescript(SCHEMA)
        for table in ("documents", "units", "images"):
            db.execute(f"DELETE FROM {table} WHERE document_id = ?", (document_id,))
        db.execute(
            "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                document_id,
                info["source_sha256"],
                info["parser"],
                info["parser_version"],
                json.dumps(info["settings"], ensure_ascii=False),
                datetime.now().astimezone().isoformat(timespec="seconds"),
                info["status"],
                info["message"],
            ),
        )
        db.executemany(
            "INSERT INTO units VALUES (?, ?, ?, ?, ?)",
            [
                (document_id, i, u["location_type"], u["location"], u["text"])
                for i, u in enumerate(parsed["units"])
            ],
        )
        db.executemany(
            "INSERT INTO images VALUES (?, ?, ?, ?, ?)",
            [
                (document_id, i["name"], i["mime_type"], i["sha256"], i["data"])
                for i in parsed["images"]
            ],
        )


def load_documents(db_path: Path = DEFAULT_DB) -> list[dict[str, Any]]:
    """청킹에 바로 넣을 수 있는 document_id, text, metadata 목록을 반환합니다."""
    if not db_path.is_file():
        raise FileNotFoundError(f"파싱 결과가 없습니다: {display_path(db_path)}")
    with closing(sqlite3.connect(db_path)) as db:
        rows = db.execute(
            "SELECT document_id, location_type, location, text FROM units "
            "ORDER BY document_id, unit_index"
        ).fetchall()
    return [
        {
            "document_id": document_id,
            "text": text,
            "metadata": {"source": document_id, location_type: location},
        }
        for document_id, location_type, location, text in rows
    ]
