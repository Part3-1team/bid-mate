"""원본 ZIP을 파싱해 형식별로 저장합니다. 외부 API를 호출하지 않습니다."""

import argparse
import hashlib
import tempfile
import time
import unicodedata
import zipfile
from pathlib import Path

from bid_mate.config import ROOT, load_config
from bid_mate.preprocessing import hwp, pdf_eda15
from bid_mate.preprocessing.parse import _extract_files
from bid_mate.preprocessing.parsed import display_name
from bid_mate.preprocessing.store import DEFAULT_DB, save_version


def database_for(name: str) -> Path:
    filename = (
        "parsed_pdf_4.sqlite"
        if name.lower().endswith(".pdf")
        else "parsed_hwp_96_v2.sqlite"
    )
    return DEFAULT_DB.with_name(filename)


PARSERS = {".hwp": (hwp, hwp.parse_hwp), ".pdf": (pdf_eda15, pdf_eda15.parse_pdf)}


def build_document(path: Path, db_path: Path) -> str:
    """파일 하나를 파싱해 저장하고 상태를 반환합니다. 실패도 기록합니다."""
    data = path.read_bytes()
    name = unicodedata.normalize("NFC", path.name)
    try:
        return parse_and_store(data, name, db_path)["save_status"]
    except KeyboardInterrupt:
        raise
    except BaseException as error:  # noqa: BLE001 - 다음 문서 계속 처리
        print(f"{name} 저장 실패: {type(error).__name__}: {error}")
        return "failed"


def parse_and_store(data: bytes, name: str, db_path: Path) -> dict:
    """문서를 열지 못해도 PDF 실패 이력을 저장하고 다음 문서를 처리한다."""
    try:
        parsed = parse_document(data, name)
    except KeyboardInterrupt:
        raise
    except BaseException as error:  # noqa: BLE001 - rhwp 패닉도 문서 단위 실패 기록
        parsed = {
            "units": [],
            "images": [],
            "warnings": [f"{type(error).__name__}: {error}"],
        }
    store_result(db_path, data, name, parsed)
    if not parsed["units"]:
        parsed["save_status"] = "failed"
    return parsed


def parse_document(data: bytes, name: str) -> dict:
    _, parse = PARSERS[Path(name).suffix.lower()]
    result = parse(data, name)
    result["source_sha256"] = hashlib.sha256(data).hexdigest()
    result["filename"] = name
    return result


def store_result(db_path: Path, data: bytes, name: str, parsed: dict) -> str:
    module, _ = PARSERS[Path(name).suffix.lower()]
    digest = hashlib.sha256(data).hexdigest()
    if (
        parsed.get("source_sha256", digest) != digest
        or parsed.get("filename", name) != name
    ):
        raise ValueError("파싱 결과와 원본이 다릅니다.")
    status = "partial" if parsed["warnings"] else "success"
    if not parsed["units"]:
        status = "failed"
        if not parsed["warnings"]:
            parsed["warnings"].append("추출한 본문이 없습니다.")

    # 파서 설치가 불완전해도 버전 조회가 최초 파싱 오류를 덮지 않도록 한다.
    try:
        version = module.parser_version()
    except FileNotFoundError:
        if status != "failed":
            raise
        version = "unknown"

    info = {
        "document_id": name,
        "source_sha256": digest,
        "parser": module.PARSER_NAME,
        "parser_version": version,
        "settings": module.SETTINGS,
        "status": status,
        "message": "\n".join(parsed["warnings"]),
    }
    parsed["save_status"] = save_version(db_path, info, parsed)
    return status


def process_zip(path: Path):
    """04에서 같은 공통 경로로 형식별 DB에 한 건씩 저장한다."""
    with zipfile.ZipFile(path) as archive:
        for item in archive.infolist():
            name = display_name(Path(item.filename).name)
            if (
                name.startswith(".")
                or "__MACOSX" in item.filename
                or Path(name).suffix.lower() not in PARSERS
            ):
                continue
            try:
                raw = archive.read(item)
                result = parse_and_store(raw, name, database_for(name))
            except KeyboardInterrupt:
                raise
            except BaseException as exc:  # noqa: BLE001 - 저장 오류도 해당 문서만 보류
                yield name, f"보류: {exc}"
            else:
                if result["save_status"] == "failed":
                    yield name, "보류: " + " / ".join(result["warnings"])
                else:
                    yield name, result["save_status"]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="파싱 결과 DB를 만듭니다.")
    parser.add_argument("--config", type=Path, default=ROOT / "configs/evaluation.yaml")
    parser.add_argument("--all", action="store_true", help="ZIP의 전체 문서를 파싱")
    parser.add_argument("--output", type=Path, help="생략하면 형식별 공유 DB에 저장")
    args = parser.parse_args(argv)

    data = load_config(args.config)["data"]
    selected = [] if args.all else data.get("selected_files") or []
    counts: dict[str, int] = {}
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="bid_mate_raw_") as temp_dir:
        paths = _extract_files(data["zip_path"], selected, Path(temp_dir))
        for number, path in enumerate(paths, 1):
            status = build_document(path, args.output or database_for(path.name))
            counts[status] = counts.get(status, 0) + 1
            print(f"[{number}/{len(paths)}] {status}: {path.name}")
    print("상태별 문서 수:", counts)
    print(f"소요 시간: {time.perf_counter() - started:.1f}초")
    print("저장:", args.output or DEFAULT_DB.parent)


if __name__ == "__main__":
    main()
