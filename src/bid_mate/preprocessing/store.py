"""파싱 결과를 SQLite에 저장하고 청킹 입력 형식으로 읽습니다."""

import hashlib
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from bid_mate.config import ROOT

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

# 기존 DB를 읽을 때는 테이블을 만들지 않습니다. 연결 결과를 저장할 때만 추가합니다.
PAGE_LINK_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS image_page_runs (
        run_id TEXT PRIMARY KEY, document_id TEXT NOT NULL, source_sha256 TEXT NOT NULL,
        source_parser_version TEXT NOT NULL, page_basis TEXT NOT NULL,
        renderer_version TEXT NOT NULL, total_pages INTEGER NOT NULL,
        requested_pages INTEGER NOT NULL, repaired_style_names INTEGER NOT NULL,
        created_at TEXT NOT NULL, assets_json TEXT NOT NULL, failed_pages_json TEXT NOT NULL,
        stale INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS image_page_occurrences (
        run_id TEXT NOT NULL REFERENCES image_page_runs(run_id),
        page INTEGER NOT NULL, image_number INTEGER NOT NULL, rendered_mime TEXT,
        status TEXT NOT NULL, method TEXT, reason TEXT,
        PRIMARY KEY (run_id, page, image_number)
    )""",
    """CREATE TABLE IF NOT EXISTS image_page_candidates (
        run_id TEXT NOT NULL, page INTEGER NOT NULL, image_number INTEGER NOT NULL,
        name TEXT NOT NULL, PRIMARY KEY (run_id, page, image_number, name),
        FOREIGN KEY (run_id, page, image_number)
            REFERENCES image_page_occurrences(run_id, page, image_number)
    )""",
)


def save_document(db_path: Path, info: dict[str, Any], parsed: dict[str, Any]) -> None:
    """문서 하나를 한 번에 저장합니다. 같은 문서가 있으면 바꿉니다."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    document_id = info["document_id"]
    with closing(sqlite3.connect(db_path)) as db, db:
        db.executescript(SCHEMA)
        if _has_page_link_tables(db):
            # 같은 원본이어도 파서·렌더링 환경이 달라질 수 있어 이전 연결을 재검수합니다.
            db.execute(
                "UPDATE image_page_runs SET stale = 1 WHERE document_id = ?",
                (document_id,),
            )
        for table in ("documents", "units", "images"):
            db.execute(f"DELETE FROM {table} WHERE document_id = ?", (document_id,))
        db.execute(
            "INSERT INTO documents (document_id, source_sha256, parser, parser_version, "
            "settings_json, created_at, status, message) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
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
            "INSERT INTO units (document_id, unit_index, location_type, location, text) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                (document_id, i, u["location_type"], u["location"], u["text"])
                for i, u in enumerate(parsed["units"])
            ],
        )
        db.executemany(
            "INSERT INTO images (document_id, name, mime_type, sha256, data) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                (document_id, i["name"], i["mime_type"], i["sha256"], i["data"])
                for i in parsed["images"]
            ],
        )


def load_documents(db_path: Path = DEFAULT_DB) -> list[dict[str, Any]]:
    """청킹에 바로 넣을 수 있는 document_id, text, metadata 목록을 반환합니다."""
    if not db_path.is_file():
        raise FileNotFoundError(f"파싱 결과가 없습니다: {db_path}")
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


def _has_page_link_tables(db: sqlite3.Connection) -> bool:
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'image_page_runs'"
        ).fetchone()
        is not None
    )


def _current_page_link_source(
    db: sqlite3.Connection, document_id: str
) -> tuple[str, str, dict[str, str]]:
    document = db.execute(
        "SELECT source_sha256, parser_version FROM documents WHERE document_id = ?",
        (document_id,),
    ).fetchone()
    if document is None:
        raise ValueError("파싱 DB에서 문서를 찾지 못했습니다.")
    images = {}
    for name, digest, content in db.execute(
        "SELECT name, sha256, data FROM images WHERE document_id = ?", (document_id,)
    ):
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError("이미지 데이터와 기록된 해시가 다릅니다.")
        images[name] = digest
    return document[0], document[1], images


def _validate_page_links(
    result: dict[str, Any], source_sha: str, images: dict[str, str]
) -> None:
    if result["source_sha256"] != source_sha:
        raise ValueError("실험 원본과 파싱 DB의 문서 해시가 다릅니다.")
    manifest = result["asset_manifest"]
    recorded = {item["name"]: item["sha256"] for item in manifest}
    if len(recorded) != len(manifest) or recorded != images:
        raise ValueError("실험 이미지 목록 또는 해시가 파싱 DB와 다릅니다.")
    if result["asset_count"] != len(images):
        raise ValueError("실험 이미지 수가 파싱 DB와 다릅니다.")
    total = result["total_pages"]
    requested = result["requested_pages"]
    if not 0 <= requested <= total:
        raise ValueError("확인한 페이지 수가 올바르지 않습니다.")
    selected_pages = result.get("requested_page_numbers")
    if selected_pages is not None and (
        len(selected_pages) != requested
        or len(set(selected_pages)) != len(selected_pages)
        or any(
            isinstance(page, bool)
            or not isinstance(page, int)
            or not 1 <= page <= total
            for page in selected_pages
        )
    ):
        raise ValueError("확인할 페이지 번호가 올바르지 않습니다.")
    seen = set()
    for item in result["occurrences"]:
        page, number = item["page"], item["image_number"]
        if (
            (page, number) in seen
            or not 1 <= page <= total
            or number < 1
            or (selected_pages is not None and page not in selected_pages)
        ):
            raise ValueError("페이지·이미지 번호가 중복되거나 올바르지 않습니다.")
        seen.add((page, number))
        candidates = item["candidates"]
        if len(set(candidates)) != len(candidates) or not set(candidates).issubset(
            images
        ):
            raise ValueError("이미지 후보가 중복되거나 파싱 DB에 없습니다.")
        expected = (
            "단일 후보"
            if len(candidates) == 1
            else "다중 후보"
            if candidates
            else "미연결"
        )
        if item["status"] != expected:
            raise ValueError("이미지 연결 상태와 후보 수가 다릅니다.")
    failed = result["failed_pages"]
    failed_numbers = [item["page"] for item in failed]
    if (
        len(set(failed_numbers)) != len(failed_numbers)
        or len(failed_numbers) > requested
        or any(not 1 <= page <= total for page in failed_numbers)
        or (
            selected_pages is not None
            and any(page not in selected_pages for page in failed_numbers)
        )
        or any(page in failed_numbers for page, _ in seen)
    ):
        raise ValueError("페이지 실패 기록이 중복되거나 올바르지 않습니다.")


def save_image_page_links(
    db_path: Path, document_id: str, result: dict[str, Any]
) -> str:
    """기존 파싱 DB에 페이지별 이미지 후보를 새 실행 기록으로 저장합니다.

    이미지 원본은 복사하지 않습니다. 기존 문서·이미지와 일치해야 저장됩니다.
    """
    return save_image_page_links_batch(db_path, [(document_id, result)])[0]


def save_image_page_links_batch(
    db_path: Path, entries: list[tuple[str, dict[str, Any]]]
) -> list[str]:
    """여러 문서의 페이지 연결을 모두 검증한 뒤 하나의 트랜잭션에 저장합니다."""
    if not entries:
        raise ValueError("저장할 문서가 없습니다.")
    document_ids = [document_id for document_id, _ in entries]
    if len(set(document_ids)) != len(document_ids):
        raise ValueError("같은 문서를 중복 저장할 수 없습니다.")
    uri = db_path.resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            db.execute("BEGIN IMMEDIATE")
            for statement in PAGE_LINK_SCHEMA:
                db.execute(statement)
            checked = []
            for document_id, result in entries:
                sha, parser_version, images = _current_page_link_source(db, document_id)
                _validate_page_links(result, sha, images)
                checked.append((document_id, result, sha, parser_version, images))
            run_ids = []
            for document_id, result, sha, parser_version, images in checked:
                run_id = uuid.uuid4().hex
                run_ids.append(run_id)
                db.execute(
                    "INSERT INTO image_page_runs (run_id, document_id, source_sha256, "
                    "source_parser_version, page_basis, renderer_version, total_pages, "
                    "requested_pages, repaired_style_names, created_at, assets_json, "
                    "failed_pages_json, stale) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                    (
                        run_id,
                        document_id,
                        sha,
                        parser_version,
                        result["page_basis"],
                        result["renderer_version"],
                        result["total_pages"],
                        result["requested_pages"],
                        result["repaired_style_names"],
                        datetime.now().astimezone().isoformat(timespec="seconds"),
                        json.dumps(images, ensure_ascii=False, sort_keys=True),
                        json.dumps(
                            {
                                "failed_pages": result["failed_pages"],
                                "requested_page_numbers": result.get(
                                    "requested_page_numbers"
                                ),
                            },
                            ensure_ascii=False,
                        ),
                    ),
                )
                for item in result["occurrences"]:
                    page, number = item["page"], item["image_number"]
                    db.execute(
                        "INSERT INTO image_page_occurrences "
                        "(run_id, page, image_number, rendered_mime, status, method, reason) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            run_id,
                            page,
                            number,
                            item["rendered_mime"],
                            item["status"],
                            item["method"],
                            item["reason"],
                        ),
                    )
                    db.executemany(
                        "INSERT INTO image_page_candidates (run_id, page, image_number, name) "
                        "VALUES (?, ?, ?, ?)",
                        [(run_id, page, number, name) for name in item["candidates"]],
                    )
            return run_ids


def load_image_page_links(db_path: Path, document_id: str) -> list[dict[str, Any]]:
    """문서의 페이지 연결 기록을 읽고 기존 결과 여부를 구분합니다.

    과거 DB에 페이지 테이블이 없다면 빈 목록을 반환하며 DB를 수정하지 않습니다.
    """
    uri = db_path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if not _has_page_link_tables(db):
            return []
        try:
            sha, parser_version, images = _current_page_link_source(db, document_id)
        except ValueError:
            sha, parser_version, images = None, None, None
        records = []
        runs = db.execute(
            "SELECT run_id, source_sha256, source_parser_version, page_basis, renderer_version, "
            "total_pages, requested_pages, repaired_style_names, created_at, "
            "assets_json, failed_pages_json, stale "
            "FROM image_page_runs WHERE document_id = ? ORDER BY created_at, run_id",
            (document_id,),
        ).fetchall()
        for (
            run_id,
            source_sha,
            source_parser,
            basis,
            renderer,
            total,
            requested,
            repairs,
            created,
            assets_json,
            failed_json,
            stale,
        ) in runs:
            saved_images = json.loads(assets_json)
            candidate_map: dict[tuple[int, int], list[str]] = {}
            for page, number, name in db.execute(
                "SELECT page, image_number, name FROM image_page_candidates "
                "WHERE run_id = ? ORDER BY page, image_number, name",
                (run_id,),
            ):
                candidate_map.setdefault((page, number), []).append(name)
            occurrences = []
            for page, number, mime, status, method, reason in db.execute(
                "SELECT page, image_number, rendered_mime, status, method, reason "
                "FROM image_page_occurrences WHERE run_id = ? ORDER BY page, image_number",
                (run_id,),
            ):
                candidates = candidate_map.get((page, number), [])
                occurrences.append(
                    {
                        "page": page,
                        "image_number": number,
                        "rendered_mime": mime,
                        "status": status,
                        "method": method,
                        "reason": reason,
                        "candidates": candidates,
                    }
                )
            coverage = json.loads(failed_json)
            # 기존 실행 기록은 실패 목록만 보관했습니다.
            if isinstance(coverage, list):
                failed, requested_numbers = coverage, None
            else:
                failed = coverage["failed_pages"]
                requested_numbers = coverage.get("requested_page_numbers")
            records.append(
                {
                    "run_id": run_id,
                    "document_id": document_id,
                    "source_sha256": source_sha,
                    "page_basis": basis,
                    "renderer_version": renderer,
                    "total_pages": total,
                    "requested_pages": requested,
                    "requested_page_numbers": requested_numbers,
                    "repaired_style_names": repairs,
                    "created_at": created,
                    "stale": bool(
                        stale
                        or sha != source_sha
                        or parser_version != source_parser
                        or images != saved_images
                    ),
                    "asset_manifest": [
                        {"name": name, "sha256": digest}
                        for name, digest in sorted(saved_images.items())
                    ],
                    "occurrences": occurrences,
                    "failed_pages": failed,
                }
            )
        return records
