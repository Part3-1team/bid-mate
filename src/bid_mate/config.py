"""yaml 설정을 읽고 검증합니다."""

from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs" / "baseline.yaml"
REQUIRED_SECTIONS = ("data", "chunking", "embedding", "retrieval", "generation")


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    """설정을 읽어 반환합니다. .env의 환경변수도 함께 불러옵니다."""
    load_dotenv(ROOT / ".env")
    config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    missing = [name for name in REQUIRED_SECTIONS if name not in config]
    if missing:
        raise ValueError(f"설정에 없는 항목: {', '.join(missing)}")

    chunking = config["chunking"]
    if not 0 <= chunking["chunk_overlap"] < chunking["chunk_size"]:
        raise ValueError("chunk_overlap은 0 이상, chunk_size 미만이어야 합니다.")

    # 상대 경로는 저장소 루트 기준으로 바꿉니다.
    config["data"]["zip_path"] = ROOT / config["data"]["zip_path"]
    return config
