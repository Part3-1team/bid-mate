"""실행별 JSONL 파일을 만들고 기록합니다."""

import json
from datetime import date
from pathlib import Path
from typing import Any

from bid_mate.config import ROOT

DEFAULT_RUNS_DIR = ROOT / "outputs" / "runs"


def create_run_file(base_dir: Path = DEFAULT_RUNS_DIR) -> Path:
    """날짜별 폴더에서 충돌하지 않는 순번의 파일을 만듭니다."""
    day_dir = base_dir / date.today().isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        path = day_dir / f"run_{number:02d}.jsonl"
        try:
            with path.open("x", encoding="utf-8"):
                pass
        except FileExistsError:
            number += 1
            continue
        return path


def append_record(path: Path, record: dict[str, Any]) -> None:
    """실행 파일에 레코드를 한 줄 추가합니다."""
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")
