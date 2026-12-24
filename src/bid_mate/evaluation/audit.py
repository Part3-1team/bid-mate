"""검수 평가셋과 설정된 문서의 연결을 API 호출 없이 확인합니다."""

import argparse
import json
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

from bid_mate.config import ROOT, load_config
from bid_mate.evaluation.dataset import load_dataset


def _name(value: str) -> str:
    return unicodedata.normalize("NFC", value.strip())


def audit_dataset(
    rows: list[dict[str, Any]], selected: list[str], zip_path: Path
) -> dict:
    """검수본 행, 설정 문서와 ZIP 파일명을 비교합니다."""
    selected_names = [_name(name) for name in selected]
    references: set[str] = set()
    malformed = []
    ids: Counter[tuple[str, str]] = Counter()
    for number, row in enumerate(rows, 1):
        ids[(str(row.get("case_id", "")), str(row.get("turn_id", "")))] += 1
        try:
            value = row.get("source_files")
            sources = json.loads(value) if isinstance(value, str) else value
            if not isinstance(sources, list) or not all(
                isinstance(x, str) for x in sources
            ):
                raise ValueError("source_files는 파일명 목록이어야 합니다.")
            references.update(_name(name) for name in sources if name.strip())
        except (ValueError, TypeError):
            malformed.append(number)

    with zipfile.ZipFile(zip_path) as archive:
        zip_names = Counter(
            _name(Path(item.filename).name)
            for item in archive.infolist()
            if not item.is_dir()
            and "__MACOSX" not in Path(item.filename).parts
            and not Path(item.filename).name.startswith(".")
            and Path(item.filename).suffix.lower() in {".hwp", ".pdf"}
        )
    if not selected_names:
        selected_names = list(zip_names)
    selected_set = set(selected_names)
    return {
        "row_count": len(rows),
        "review_status_counts": dict(
            Counter(str(row.get("review_status", "")) for row in rows)
        ),
        "empty_reviewed_answer_count": sum(
            not str(row.get("reviewed_answer") or "").strip() for row in rows
        ),
        "runtime_fields_missing_count": sum(
            not all(key in row for key in ("question_id", "question", "answer", "turn"))
            for row in rows
        ),
        "referenced_count": len(references),
        "selected_count": len(selected_names),
        "missing_from_selection": sorted(references - selected_set),
        "unreferenced_selection": sorted(selected_set - references),
        "missing_from_zip": sorted(
            name for name in selected_set if not zip_names[name]
        ),
        "duplicate_selected": sorted(
            name for name, count in Counter(selected_names).items() if count > 1
        ),
        "duplicate_zip_names": sorted(
            name for name in selected_set if zip_names[name] > 1
        ),
        "duplicate_case_turn": [list(key) for key, count in ids.items() if count > 1],
        "invalid_source_rows": malformed,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="검수 평가셋과 대상 문서를 점검합니다."
    )
    parser.add_argument("dataset", type=Path, help="검수본 JSONL 파일")
    parser.add_argument("--config", type=Path, default=ROOT / "configs/evaluation.yaml")
    args = parser.parse_args()
    config = load_config(args.config)
    result = audit_dataset(
        load_dataset(args.dataset),
        config["data"]["selected_files"],
        config["data"]["zip_path"],
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
