"""rhwp를 불러올 수 없는 환경(Linux 휠 오류 등)에서의 파싱 모듈 동작을 확인합니다."""

import importlib
import sys
from pathlib import Path

import pytest

PARSE_MODULE = "bid_mate.preprocessing.parse"


@pytest.fixture
def parse_without_rhwp(monkeypatch):
    # sys.modules 값을 None으로 두면 해당 모듈의 import가 ImportError로 실패합니다.
    monkeypatch.setitem(sys.modules, "rhwp", None)
    monkeypatch.delitem(sys.modules, PARSE_MODULE, raising=False)
    return importlib.import_module(PARSE_MODULE)


def test_parse_module_imports_without_rhwp(parse_without_rhwp) -> None:
    assert ".hwp" in parse_without_rhwp.SUPPORTED_SUFFIXES


def test_load_hwp_without_rhwp_raises_clear_error(parse_without_rhwp) -> None:
    with pytest.raises(RuntimeError, match="rhwp를 불러오지 못해"):
        parse_without_rhwp._load_hwp(Path("sample.hwp"))
