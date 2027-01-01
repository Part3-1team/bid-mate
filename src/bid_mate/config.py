"""yaml 설정을 읽고 검증합니다."""

from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs" / "baseline.yaml"
REQUIRED_SECTIONS = ("data", "chunking", "embedding", "retrieval", "generation")


def should_save_results(config: dict[str, Any]) -> bool:
    """실행 결과 저장 설정을 확인하고, 없으면 저장하지 않습니다."""
    logging = config.get("logging", {})
    if not isinstance(logging, dict):
        raise ValueError("logging은 설정 항목이어야 합니다.")  # noqa: TRY004
    save_results = logging.get("save_results", False)
    if not isinstance(save_results, bool):
        raise ValueError("logging.save_results는 true 또는 false여야 합니다.")  # noqa: TRY004
    return save_results


def load_config(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    """설정을 읽어 반환합니다. .env의 환경변수도 함께 불러옵니다.

    상대 경로는 저장소 루트 기준으로 읽습니다. 설정에 `base`가 있으면
    그 파일을 먼저 읽고, 이 파일에 적은 값만 덮어씁니다.
    """
    load_dotenv(ROOT / ".env")
    path = _resolve(path)
    config = _read_with_base(path)

    missing = [name for name in REQUIRED_SECTIONS if name not in config]
    if missing:
        raise ValueError(f"설정에 없는 항목: {', '.join(missing)}")

    chunking = config["chunking"]
    if not 0 <= chunking["chunk_overlap"] < chunking["chunk_size"]:
        raise ValueError("chunk_overlap은 0 이상, chunk_size 미만이어야 합니다.")

    top_k = config["retrieval"].get("top_k")
    if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
        raise ValueError("retrieval.top_k는 1 이상의 정수여야 합니다.")
    # fetch_k·diversity·mode 같은 검색 설정 오류도 인덱스를 만들기(임베딩 비용) 전에 알립니다.
    # 설정만 읽는 곳에서 FAISS·LangChain을 불러오지 않도록 여기서 import합니다.
    from bid_mate.retrieval.search import get_retrieval_options

    get_retrieval_options(config)

    should_save_results(config)

    # 상대 경로는 저장소 루트 기준으로 바꿉니다.
    config["data"]["zip_path"] = _resolve(config["data"]["zip_path"])
    parsed_dbs = config["data"].get("parsed_dbs")
    if parsed_dbs is not None:
        if (
            not isinstance(parsed_dbs, list)
            or not parsed_dbs
            or not all(isinstance(item, str) and item.strip() for item in parsed_dbs)
        ):
            raise ValueError("data.parsed_dbs는 파일 경로 목록이어야 합니다.")
        config["data"]["parsed_dbs"] = [_resolve(item) for item in parsed_dbs]
    # 실행 기록에 남기려고 실제로 읽은 설정 파일을 적어 둡니다.
    config["config_file"] = display_path(path)
    return config


def _resolve(path: str | Path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else ROOT / path


def display_path(path: str | Path) -> str:
    """화면과 기록에 남길 경로를 반환합니다.

    절대 경로에는 사용자 이름이 들어갈 수 있어 저장소 루트 기준으로 바꿉니다.
    저장소 밖의 파일은 이름만 남깁니다.
    """
    path = Path(path)
    if not path.is_absolute():
        return path.as_posix()
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def _read_with_base(path: Path, seen: tuple[Path, ...] = ()) -> dict[str, Any]:
    """`base` 설정을 먼저 읽고 현재 파일의 값으로 덮어씁니다."""
    if path in seen:
        raise ValueError(f"설정 파일이 서로를 base로 참조합니다: {display_path(path)}")
    config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    base = config.pop("base", None)
    if base is None:
        return config
    # base는 현재 설정 파일이 있는 폴더 기준입니다.
    base_config = _read_with_base((path.parent / base).resolve(), (*seen, path))
    return _merge(base_config, config)


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """섹션(dict)은 항목별로 합치고, 그 밖의 값(목록 포함)은 통째로 바꿉니다."""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged
