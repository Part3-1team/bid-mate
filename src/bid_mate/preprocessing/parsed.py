"""팀에서 공유한 파싱 결과 DB(sqlite)를 청킹 입력 형식으로 읽습니다.

ZIP을 직접 파싱하지 않고, 구글 드라이브에서 받은 파싱 결과를 그대로 씁니다.
두 가지 형식을 읽습니다.

- 팀 공통 형식(`store.py`): `documents`·`units` 표. HWP 파싱 결과가 이 형식이다.
- PDF 15차 형식: `documents.output_json`에 쪽별 결과(`pages`)가 들어 있다.
"""

import json
import logging
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def display_name(name: str) -> str:
    """UTF-8 표시 비트가 빠진 ZIP 이름(cp437로 깨진 한글)을 복원하고 NFC로 맞춥니다."""
    try:
        name = name.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass  # 깨지지 않은 이름은 그대로 둡니다.
    return unicodedata.normalize("NFC", name)


def check_parsed_dbs(db_paths: list[Path]) -> None:
    """설정한 파싱 결과 DB가 모두 있는지 확인합니다."""
    missing = [path for path in db_paths if not path.is_file()]
    if missing:
        names = ", ".join(path.name for path in missing)
        raise FileNotFoundError(
            f"현재 파싱된 문서가 없습니다. 파싱부터 해주세요.\n누락된 DB: {names}\n"
            "공유된 DB는 팀 드라이브에서 받아 data/processed/parsing/에 넣어 주세요."
        )


def load_parsed_documents(
    db_paths: list[Path], selected_files: list[str] | None = None
) -> list[dict[str, Any]]:
    """여러 파싱 결과 DB를 읽어 document_id, text, metadata 목록을 반환합니다.

    `selected_files`가 있으면 그 문서만 남기고, DB에 없는 파일은 오류로 알립니다.
    """
    check_parsed_dbs(db_paths)
    documents: list[dict[str, Any]] = []
    sources: dict[str, str] = {}
    failed = set()
    for db_path in db_paths:
        for document in _read_db(db_path, failed if selected_files else None):
            name = document["document_id"]
            if sources.setdefault(name, db_path.name) != db_path.name:
                raise ValueError(
                    f"같은 문서가 두 DB에 있습니다: {name} "
                    f"({sources[name]}, {db_path.name})"
                )
            documents.append(document)

    if selected_files:
        selected = {unicodedata.normalize("NFC", name) for name in selected_files}
        missing = selected - set(sources) - failed
        if missing:
            raise FileNotFoundError(
                f"파싱 결과 DB에서 찾지 못한 파일: {', '.join(sorted(missing))}"
            )
        documents = [doc for doc in documents if doc["document_id"] in selected]

    if not documents:
        raise ValueError("파싱 결과 DB에서 읽은 본문이 없습니다.")
    return documents


def _read_db(db_path: Path, failed: set[str] | None = None) -> list[dict[str, Any]]:
    """표 구조로 DB 형식을 구분해 읽습니다. 원본 DB는 읽기 전용으로 엽니다."""
    uri = db_path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master")}
        columns = (
            {row[1] for row in db.execute("PRAGMA table_info(documents)")}
            if "documents" in tables
            else set()
        )
        if "parsing_versions" in tables:
            if failed is not None and "output_json" in columns:
                failed.update(
                    display_name(row[0])
                    for row in db.execute(
                        "SELECT original_name FROM parsing_versions "
                        "WHERE active=1 AND decision='failed'"
                    )
                )
            # 기존 DB는 버전 행이 없는 원본을 계속 사용하고, 보류본은 제외한다.
            key = "document_id" if "units" in tables else "document_key"
            label = "document_id" if "units" in tables else "filename"
            db.execute(f"""
                CREATE TEMP VIEW searchable AS
                SELECT d.*, COALESCE(v.original_name, d.{label}) AS search_name
                FROM main.documents d
                LEFT JOIN parsing_versions v ON v.result_id=d.{key}
                WHERE (v.active=1 AND v.decision != 'failed') OR (v.result_id IS NULL AND NOT EXISTS (
                    SELECT 1 FROM parsing_versions chosen
                    WHERE chosen.source_hash=d.source_sha256 AND chosen.active=1
                ))
            """)
        elif "units" in tables:
            db.execute(
                "CREATE TEMP VIEW searchable AS SELECT *, document_id AS search_name FROM documents"
            )
        elif "output_json" in columns:
            db.execute(
                "CREATE TEMP VIEW searchable AS SELECT *, filename AS search_name FROM documents"
            )
        if "units" in tables:
            return _read_store(db, db_path.name)
        if "output_json" in columns:
            return _read_pdf15(db)
    raise ValueError(f"읽을 수 없는 파싱 결과 DB 형식입니다: {db_path.name}")


def _read_store(db: sqlite3.Connection, db_name: str) -> list[dict[str, Any]]:
    """팀 공통 형식을 읽습니다. 파싱에 실패한 문서는 빼고 경고를 남깁니다."""
    failed = [
        row[0]
        for row in db.execute(
            "SELECT document_id FROM documents WHERE status = 'failed'"
        )
    ]
    for name in failed:
        logger.warning(
            "파싱 실패 문서를 제외합니다: %s (%s)", display_name(name), db_name
        )

    rows = db.execute(
        "SELECT d.search_name, u.location_type, u.location, u.text FROM units u "
        "JOIN searchable d ON d.document_id = u.document_id "
        "WHERE d.status != 'failed' ORDER BY u.document_id, u.unit_index"
    ).fetchall()
    return [
        _make_document(display_name(document_id), location_type, location, text)
        for document_id, location_type, location, text in rows
        if text.strip()
    ]


def with_table_rows(text: str, rows: list) -> str:
    """청킹 전에 병합된 셀의 열·행 범위를 값과 함께 보존한다."""
    lines = []
    for row in rows:
        cells = []
        for col, height, width, value in row:
            if value.strip():
                cells.append(f"{col + 1}열({height}행×{width}열): {value.strip()}")
        if cells:
            lines.append(" | ".join(cells))
    return "\n".join([text, *lines])


def _read_pdf15(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """PDF 15차 형식을 읽습니다. 쪽 번호(1부터)를 기존 page(0부터)로 바꿉니다."""
    documents = []
    for filename, output_json in db.execute(
        "SELECT search_name, output_json FROM searchable ORDER BY search_name"
    ):
        name = display_name(filename)
        for page in json.loads(output_json)["pages"]:
            text = page.get("gfm") or ""
            if page.get("mode") == "B":
                text = with_table_rows(text, page["rows"])
            if text.strip():
                documents.append(_make_document(name, "page", page["page"] - 1, text))
    return documents


def _make_document(
    name: str, location_type: str, location: int, text: str
) -> dict[str, Any]:
    """청킹 입력 형식으로 만듭니다.

    page는 parse.py와 같이 0부터 센다(PDF). section은 HWP 구역 번호로 1부터 센다.
    """
    return {
        "document_id": name,
        "text": text,
        "metadata": {"source": name, location_type: location},
    }
