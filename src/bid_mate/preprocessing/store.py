"""파싱 결과를 SQLite에 저장하고 청킹 입력 형식으로 읽습니다."""

import hashlib
import json
import sqlite3
from collections import Counter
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
    if "source_sha256" in parsed or "pages" in parsed:
        save_version(db_path, info, parsed)
        return
    db_path.parent.mkdir(parents=True, exist_ok=True)
    document_id = info["document_id"]
    with closing(sqlite3.connect(db_path)) as db, db:
        db.executescript(SCHEMA)
        for table in ("documents", "units", "images"):
            db.execute(f"DELETE FROM {table} WHERE document_id = ?", (document_id,))
        _insert_document(db, info, parsed)


def _insert_document(db: sqlite3.Connection, info: dict, parsed: dict) -> None:
    document_id = info["document_id"]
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


# 기존 DB의 문서는 채택 기록을 만들기 전까지 그대로 검색한다.
VERSION_SCHEMA = """
CREATE TABLE IF NOT EXISTS parsing_versions (
    result_id TEXT PRIMARY KEY,
    source_hash TEXT NOT NULL,
    original_name TEXT NOT NULL,
    result_hash TEXT NOT NULL,
    decision TEXT NOT NULL,
    active INTEGER NOT NULL,
    details TEXT NOT NULL,
    UNIQUE(source_hash, result_hash)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_result
ON parsing_versions(source_hash) WHERE active = 1;
"""


def _preserves_rows(old: list, new: list) -> bool:
    """같은 개수의 다른 행으로 바뀌어도 기존 행을 잃으면 교체하지 않는다."""

    def counts(rows):
        return Counter(json.dumps(r, ensure_ascii=False) for r in rows)

    return counts(old) <= counts(new)


def save_version(db_path: Path, info: dict, parsed: dict) -> str:
    """기존 문서를 보존하고 같은 원본의 변경 결과만 한 트랜잭션으로 추가한다."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    source = info["source_sha256"]
    name = info["document_id"]
    pages = parsed.get("pages", [])
    decision = parsed.get("selected") if pages else "HWP"
    if (
        info["status"] == "failed"
        or not parsed["units"]
        or (pages and any("OCR 오류" in w for w in parsed["warnings"]))
    ):
        decision = None
    images = sorted((img["name"], img["sha256"]) for img in parsed["images"])
    content = [pages or parsed["units"], images, decision, info["message"]]
    digest = hashlib.sha256(
        json.dumps(content, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    result_id = f"{source}-{digest}"
    with closing(sqlite3.connect(db_path, timeout=30)) as db, db:
        columns = {col[1] for col in db.execute("PRAGMA table_info(documents)")}
        pdf_db = "output_json" in columns
        if pdf_db and not pages:
            raise ValueError("PDF 전용 DB에는 페이지 결과가 필요합니다.")
        if not columns and db_path.name == "parsed_pdf_4.sqlite":
            raise FileNotFoundError("기존 PDF 공유 DB를 먼저 준비하세요.")
        has_versions = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='parsing_versions'"
        ).fetchone()

        def is_duplicate() -> bool:
            return (
                db.execute(
                    "SELECT 1 FROM parsing_versions WHERE source_hash=? AND result_hash=?",
                    (source, digest),
                ).fetchone()
                is not None
            )

        if has_versions and is_duplicate():
            return "중복"

        column = "filename" if pdf_db else "document_id"
        existing = []
        if columns:
            existing = db.execute(
                f"SELECT {column}, source_sha256 FROM documents WHERE source_sha256=? OR {column}=?",
                (source, name),
            ).fetchall()
        if any(sha != source for _, sha in existing):
            raise ValueError("같은 이름의 다른 원본입니다. 파일명을 구분하세요.")
        if not pages:
            units = [
                (u["location_type"], u["location"], u["text"]) for u in parsed["units"]
            ]
            for doc_id, _ in existing:
                previous = db.execute(
                    "SELECT location_type, location, text FROM units "
                    "WHERE document_id=? ORDER BY unit_index",
                    (doc_id,),
                ).fetchall()
                assets = db.execute(
                    "SELECT name, sha256 FROM images WHERE document_id=? ORDER BY name",
                    (doc_id,),
                ).fetchall()
                if previous == units and assets == images:
                    return "중복"

        # 중복 검사가 끝난 뒤에만 스키마와 쓰기 트랜잭션을 준비한다.
        if not columns:
            db.executescript(SCHEMA)
        if not has_versions:
            db.executescript(VERSION_SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        # 쓰기 잠금을 기다리는 동안 다른 작업자가 저장한 결과도 확인한다.
        if is_duplicate():
            return "중복"

        # 실패 기록은 이름 충돌 검사에는 쓰되, 보호할 검색본으로 세지 않는다.
        has_prior = bool(existing)
        if existing and not pdf_db:
            has_prior = bool(
                db.execute(
                    "SELECT 1 FROM documents WHERE source_sha256=? AND status != 'failed' LIMIT 1",
                    (source,),
                ).fetchone()
            )
        active = decision is not None and (not has_prior or decision == "B")
        current = db.execute(
            "SELECT original_name, details FROM parsing_versions WHERE source_hash=? AND active=1",
            (source,),
        ).fetchone()
        if current and active:
            prior = json.loads(current[1])
            current_mode = prior.get("selected", "B")
            active = (
                bool(pages)
                and len(pages) == len(prior["pages"])
                and all(
                    p["score"]["b"] >= old["score"][current_mode.lower()]
                    and p["A"] == old["A"]
                    and _preserves_rows(old[current_mode]["rows"], p["B"]["rows"])
                    for p, old in zip(pages, prior["pages"], strict=True)
                )
                and sum(p["score"]["b"] for p in pages)
                > sum(p["score"][current_mode.lower()] for p in prior["pages"])
            )
        if active:
            db.execute(
                "UPDATE parsing_versions SET active=0 WHERE source_hash=?", (source,)
            )
        if existing:
            from bid_mate.preprocessing.parsed import display_name

            name = current[0] if current else display_name(existing[0][0])
        version_name = (
            name
            if not existing
            else f"{Path(name).stem}_{digest[:16]}{Path(name).suffix}"
        )
        details = {"pages": pages, "warnings": parsed["warnings"], "selected": decision}
        if pdf_db:
            output = {
                "filename": version_name,
                "document_key": result_id,
                "sha256": source,
                "mode": decision or "review",
                "version": "v15-AB",
                "pages": [
                    {
                        "page": p["page"],
                        "mode": decision,
                        "gfm": p[decision or "A"]["text"],
                        "rows": p[decision or "A"]["rows"],
                        "ocr": p["ocr"],
                    }
                    for p in pages
                ],
            }
            db.execute(
                "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?)",
                (
                    result_id,
                    version_name,
                    source,
                    result_id,
                    "v15-AB",
                    json.dumps(output, ensure_ascii=False),
                ),
            )
        else:
            _insert_document(db, dict(info, document_id=version_name), parsed)
        db.execute(
            "INSERT INTO parsing_versions VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                result_id if pdf_db else version_name,
                source,
                current[0] if current else name,
                digest,
                decision or "review",
                active,
                json.dumps(details, ensure_ascii=False),
            ),
        )
        return (
            f"검색 채택 {decision}"
            if active
            else "보관 · 기존 검색본 유지 또는 검토 필요"
        )


def load_documents(db_path: Path = DEFAULT_DB) -> list[dict[str, Any]]:
    """청킹에 바로 넣을 수 있는 document_id, text, metadata 목록을 반환합니다."""
    if not db_path.is_file():
        raise FileNotFoundError(f"파싱 결과가 없습니다: {display_path(db_path)}")
    from bid_mate.preprocessing.parsed import _read_db

    return _read_db(db_path)
