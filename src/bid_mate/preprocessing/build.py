"""원본 ZIP을 파싱해 parsed.sqlite를 만듭니다. 외부 API를 호출하지 않습니다."""

import argparse
import hashlib
import tempfile
import time
import unicodedata
from pathlib import Path

from bid_mate.config import ROOT, display_path, load_config
from bid_mate.preprocessing import hwp, pdf
from bid_mate.preprocessing.parse import _extract_files
from bid_mate.preprocessing.store import DEFAULT_DB, save_document

# 파일 형식별 파서. PDF 파서를 바꾸려면 pdf.py만 고치면 됩니다.
PARSERS = {".hwp": (hwp, hwp.parse_hwp), ".pdf": (pdf, pdf.parse_pdf)}


def build_document(path: Path, db_path: Path) -> str:
    """파일 하나를 파싱해 저장하고 상태를 반환합니다. 실패도 기록합니다."""
    module, parse = PARSERS[path.suffix.lower()]
    name = unicodedata.normalize("NFC", path.name)
    data = path.read_bytes()
    parsed = {"units": [], "images": [], "warnings": []}
    try:
        parsed = parse(data, name)
        if not parsed["units"]:
            status = "failed"
            parsed["warnings"].append("추출한 본문이 없습니다.")
        else:
            status = "partial" if parsed["warnings"] else "success"
    except KeyboardInterrupt:
        raise
    except BaseException as error:  # noqa: BLE001 - rhwp 패닉 포함
        status = "failed"
        parsed["warnings"] = [f"{type(error).__name__}: {error}"]

    info = {
        "document_id": name,
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "parser": module.PARSER_NAME,
        "parser_version": module.parser_version(),
        "settings": module.SETTINGS,
        "status": status,
        "message": "\n".join(parsed["warnings"]),
    }
    save_document(db_path, info, parsed)
    return status


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="파싱 결과 DB를 만듭니다.")
    parser.add_argument("--config", type=Path, default=ROOT / "configs/evaluation.yaml")
    parser.add_argument("--all", action="store_true", help="ZIP의 전체 문서를 파싱")
    parser.add_argument("--output", type=Path, default=DEFAULT_DB)
    args = parser.parse_args(argv)

    data = load_config(args.config)["data"]
    selected = [] if args.all else data.get("selected_files") or []
    counts: dict[str, int] = {}
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="bid_mate_raw_") as temp_dir:
        paths = _extract_files(data["zip_path"], selected, Path(temp_dir))
        for number, path in enumerate(paths, 1):
            status = build_document(path, args.output)
            counts[status] = counts.get(status, 0) + 1
            print(f"[{number}/{len(paths)}] {status}: {path.name}")
    print("상태별 문서 수:", counts)
    print(f"소요 시간: {time.perf_counter() - started:.1f}초")
    print("저장:", display_path(args.output))


if __name__ == "__main__":
    main()
