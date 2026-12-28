"""HWP 스타일 이름의 잘못된 UTF-16을 메모리 안에서만 보정합니다."""

import io
import zlib

import olefile

STYLE_TAG = 26


def _fix_style_names(docinfo: bytes) -> tuple[bytes, int]:
    """스타일 이름에서 짝이 없는 UTF-16 문자를 '?'로 바꿉니다. 길이는 같습니다."""
    data = bytearray(docinfo)
    position, changed = 0, 0
    while position < len(data):
        if position + 4 > len(data):
            raise ValueError("DocInfo 레코드 헤더가 잘렸습니다.")
        header = int.from_bytes(data[position : position + 4], "little")
        position += 4
        tag, size = header & 0x3FF, header >> 20
        if size == 0xFFF:
            if position + 4 > len(data):
                raise ValueError("DocInfo 확장 크기 정보가 잘렸습니다.")
            size = int.from_bytes(data[position : position + 4], "little")
            position += 4
        if position + size > len(data):
            raise ValueError("DocInfo 레코드 본문이 잘렸습니다.")
        if tag == STYLE_TAG:
            offset = position
            for _ in range(2):
                if offset + 2 > position + size:
                    raise ValueError("스타일 이름 길이 정보가 잘렸습니다.")
                count = int.from_bytes(data[offset : offset + 2], "little")
                start, end = offset + 2, offset + 2 + count * 2
                if end > position + size:
                    raise ValueError("스타일 이름이 잘렸습니다.")
                text = bytes(data[start:end]).decode("utf-16-le", "surrogatepass")
                fixed = "".join("?" if 0xD800 <= ord(c) <= 0xDFFF else c for c in text)
                if fixed != text:
                    data[start:end] = fixed.encode("utf-16-le")
                    changed += 1
                offset = end
        position += size
    return bytes(data), changed


def repair_style_names(source: bytes) -> tuple[bytes, int]:
    """보정한 HWP 바이트와 바꾼 이름 수를 반환합니다. 원본은 바꾸지 않습니다."""
    buffer = io.BytesIO(source)
    with olefile.OleFileIO(buffer, write_mode=True) as hwp:
        header = hwp.openstream("FileHeader").read()
        if len(header) <= 36:
            raise ValueError("HWP 파일 헤더가 잘렸습니다.")
        compressed = bool(header[36] & 1)
        stored = hwp.openstream("DocInfo").read()
        docinfo = zlib.decompress(stored, -15) if compressed else stored
        fixed, changed = _fix_style_names(docinfo)
        if not changed:
            return source, 0
        if compressed:
            packer = zlib.compressobj(9, zlib.DEFLATED, -15)
            fixed = packer.compress(fixed) + packer.flush()
        if len(fixed) > len(stored):
            raise ValueError("보정한 DocInfo가 더 커서 덮어쓸 수 없습니다.")
        # olefile은 같은 길이만 쓸 수 있어 남는 자리를 0으로 채웁니다.
        hwp.write_stream("DocInfo", fixed.ljust(len(stored), b"\0"))
    return buffer.getvalue(), changed
