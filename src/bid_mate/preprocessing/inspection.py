"""저장된 파싱 결과와 원본을 조회하고 별도 DB에서 재실험합니다."""

import hashlib
import sqlite3
import tempfile
import unicodedata
from contextlib import closing
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from bid_mate.preprocessing.build import build_document


def _connect(db_path: Path) -> sqlite3.Connection:
    """기존 DB를 실수로 생성하거나 수정하지 않도록 읽기 전용으로 엽니다."""
    return sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)


def list_documents(db_path: Path) -> list[dict]:
    """문서별 상태와 원본 해시를 반환합니다."""
    with closing(_connect(db_path)) as db:
        rows = db.execute(
            "SELECT document_id, status, message, source_sha256 "
            "FROM documents ORDER BY document_id"
        ).fetchall()
    return [
        dict(zip(("document_id", "status", "message", "sha256"), row)) for row in rows
    ]


def read_document(db_path: Path, document_id: str) -> dict:
    """문서 하나의 파싱 정보, 본문과 이미지 목록을 읽습니다."""
    with closing(_connect(db_path)) as db:
        row = db.execute(
            "SELECT status, message, source_sha256 FROM documents WHERE document_id = ?",
            (document_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"DB에 문서가 없습니다: {document_id}")
        units = db.execute(
            "SELECT location_type, location, text FROM units "
            "WHERE document_id = ? ORDER BY unit_index",
            (document_id,),
        ).fetchall()
        images = db.execute(
            "SELECT name, mime_type, length(data) FROM images "
            "WHERE document_id = ? ORDER BY name",
            (document_id,),
        ).fetchall()
    return {
        "document_id": document_id,
        "status": row[0],
        "message": row[1],
        "sha256": row[2],
        "units": units,
        "images": images,
    }


def _display_name(name: str) -> str:
    """UTF-8 표시 비트가 빠진 ZIP 이름도 표시용으로 복원해 봅니다."""
    try:
        name = name.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return unicodedata.normalize("NFC", name)


def read_original(zip_path: Path, document: dict) -> tuple[str, bytes]:
    """이름과 SHA-256이 모두 일치하는 ZIP 원본 한 개를 반환합니다."""
    expected = _display_name(document["document_id"])
    matches = []
    with ZipFile(zip_path) as archive:
        for info in archive.infolist():
            path = PurePosixPath(info.filename)
            if info.is_dir() or "__MACOSX" in path.parts or path.name.startswith("._"):
                continue
            if _display_name(path.name) != expected:
                continue
            data = archive.read(info)
            if hashlib.sha256(data).hexdigest() == document["sha256"]:
                matches.append((expected, data))
    if len(matches) != 1:
        raise ValueError(f"이름과 해시가 일치하는 원본이 {len(matches)}개입니다.")
    return matches[0]


def compare_documents(before: dict, after: dict) -> dict:
    """같은 원본에서 나온 두 결과의 상태와 본문·이미지 수를 비교합니다."""
    if before["sha256"] != after["sha256"]:
        raise ValueError("원본 해시가 달라 두 결과를 비교할 수 없습니다.")
    old_text = "\n".join(unit[2] for unit in before["units"])
    new_text = "\n".join(unit[2] for unit in after["units"])
    return {
        "문서": after["document_id"],
        "상태(전)": before["status"],
        "상태(후)": after["status"],
        "글자(전)": len(old_text),
        "글자(후)": len(new_text),
        "본문 동일": old_text == new_text if old_text and new_text else None,
        "이미지(전)": len(before["images"]),
        "이미지(후)": len(after["images"]),
        "경고(후)": after["message"],
    }


def reparse_document(zip_path: Path, document: dict, output: Path) -> str:
    """원본 한 개를 새 DB에 파싱합니다. 기존 파일은 덮어쓰지 않습니다."""
    name, data = read_original(zip_path, document)
    if Path(name).suffix.lower() != ".hwp":
        raise ValueError("이 실험은 HWP 문서만 지원합니다.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb"):
        pass
    with tempfile.TemporaryDirectory(prefix="bid_mate_check_") as temp:
        path = Path(temp) / name
        path.write_bytes(data)
        return build_document(path, output)
