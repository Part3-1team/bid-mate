"""WMF 저장과 깨진 스타일 이름 보정을 확인합니다."""

from bid_mate.preprocessing import hwp
from bid_mate.preprocessing.repair import _fix_style_names


def test_wmf_requires_header_and_full_size():
    header = b"\x01\x00\x09\x00\x00\x03" + (20).to_bytes(4, "little")
    content = header + b"\0" * 30

    assert hwp._is_wmf(content)
    assert not hwp._is_wmf(content[:20])  # 잘린 파일
    assert not hwp._is_wmf(b"")


def test_lone_surrogate_in_style_name_is_replaced():
    name = (1).to_bytes(2, "little") + b"\x19\xd9"
    payload = name + name
    record = (26 | (len(payload) << 20)).to_bytes(4, "little") + payload

    fixed, changed = _fix_style_names(record)

    assert changed == 2
    assert len(fixed) == len(record)
    assert fixed.count("?".encode("utf-16-le")) == 2
