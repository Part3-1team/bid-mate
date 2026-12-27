"""셀 안에 든 표가 파싱 결과에서 빠지지 않는지 확인합니다."""

import pytest

from bid_mate.preprocessing import hwp


def test_nested_table_is_kept():
    try:
        hwp._load_native()
        from rhwp.ir import nodes
    except (ImportError, OSError) as error:
        pytest.skip(f"rhwp를 불러올 수 없습니다: {error}")

    prov = nodes.Provenance(section_idx=0, para_idx=0)

    def table(blocks):
        cell = nodes.TableCell(row=0, col=0, grid_index=0, blocks=blocks)
        return nodes.TableBlock(
            rows=1, cols=1, cells=[cell], html="", text="", prov=prov
        )

    inner = table([nodes.ParagraphBlock(text="제본 50부", prov=prov)])
    outer = table([nodes.ParagraphBlock(text="최종보고서", prov=prov), inner])
    document = nodes.HwpDocument(body=[outer])

    assert "50부" not in document.to_markdown()
    text = hwp.section_markdown(document)
    assert "최종보고서" in text
    assert text.count("제본 50부") == 1
