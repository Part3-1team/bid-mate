"""JSONL 형식의 평가셋을 읽습니다."""

import json
from pathlib import Path
from typing import Any


def load_dataset(path: Path) -> list[dict[str, Any]]:
    """JSONL 파일을 읽어 문항 목록을 반환합니다."""
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]
