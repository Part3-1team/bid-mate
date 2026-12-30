"""제목 기준 청킹(chunking.strategy: heading) 테스트. API를 부르지 않습니다."""

import pytest
from langchain_text_splitters import RecursiveCharacterTextSplitter

from bid_mate.chunking.chunk import chunk_documents
from bid_mate.chunking.heading import clean_page, heading_level, split_by_headings
from bid_mate.generation.context import source_label


def _config(**chunking) -> dict:
    return {"chunking": {"chunk_size": 100, "chunk_overlap": 20, **chunking}}


def test_heading_level() -> None:
    assert heading_level("Ⅰ. 사업 개요") == 1
    assert heading_level("## IV. 제안 요구사항") == 1
    assert heading_level("**2. 추진 배경**") == 2
    assert heading_level("2. 추진 배경", levels=1) is None
    assert heading_level("1. 이 사업은 학사 시스템을 고도화한다") is None  # 문장
    assert heading_level("사업 개요") is None


def test_clean_page_removes_page_numbers_and_images() -> None:
    text = "본문\n- 4 -\n![image](a.png)\n\n\n\n다음 줄   "
    assert clean_page(text) == "본문\n\n다음 줄"


def test_short_sections_are_packed_and_chapters_start_new_chunks() -> None:
    splitter = RecursiveCharacterTextSplitter(chunk_size=100, chunk_overlap=20)
    text = "Ⅰ. 개요\n1. 목적\n목적 설명\n2. 범위\n범위 설명\nⅡ. 요구사항\n요구 내용"
    assert split_by_headings(text, splitter, 100) == [
        "Ⅰ. 개요\n\n1. 목적\n목적 설명\n\n2. 범위\n범위 설명",
        "Ⅱ. 요구사항\n요구 내용",
    ]


def test_heading_strategy_merges_pages_and_records_start_page() -> None:
    documents = [
        {
            "document_id": "a.hwp",
            "text": "Ⅰ. 개요\n" + "가" * 90,
            "metadata": {"source": "a.hwp", "page": 1},
        },
        {
            "document_id": "a.hwp",
            "text": "- 2 -",
            "metadata": {"source": "a.hwp", "page": 2},
        },
        {
            "document_id": "a.hwp",
            "text": "Ⅱ. 요구\n" + "나" * 50,
            "metadata": {"source": "a.hwp", "page": 3},
        },
    ]
    chunks = chunk_documents(documents, _config(strategy="heading"))
    assert [c["chunk_id"] for c in chunks] == ["a.hwp__0001", "a.hwp__0002"]
    assert [c["metadata"]["page"] for c in chunks] == [1, 3]
    assert chunks[1]["text"].startswith("Ⅱ. 요구")


def test_heading_strategy_keeps_hwp_section_apart_from_page() -> None:
    # HWP 구역 번호를 page로 남기면 출처가 "2번째 구역"이 아니라 "3쪽"으로 표시됩니다.
    documents = [
        {
            "document_id": "a.hwp",
            "text": f"{numeral}. 개요\n" + "가" * 90,
            "metadata": {"source": "a.hwp", "section": section},
        }
        for section, numeral in ((1, "Ⅰ"), (2, "Ⅱ"))
    ]
    chunks = chunk_documents(documents, _config(strategy="heading"))
    assert [c["metadata"] for c in chunks] == [
        {"source": "a.hwp", "section": 1},
        {"source": "a.hwp", "section": 2},
    ]
    assert source_label(chunks[1]) == "a.hwp, HWP 2번째 구역"


def test_recursive_is_default_and_tables_are_converted_first() -> None:
    documents = [
        {
            "document_id": "b.pdf",
            "text": "<table><tr><td>가</td><td>나</td></tr></table>",
            "metadata": {"page": 1},
        }
    ]
    chunks = chunk_documents(documents, _config(html_tables="text"))
    assert chunks[0]["text"] == "가 | 나"
    with pytest.raises(ValueError, match="strategy"):
        chunk_documents(documents, _config(strategy="semantic"))


def test_html_table_to_markdown_with_header() -> None:
    from bid_mate.chunking.tables import html_tables_to_text

    text = html_tables_to_text(
        "<table><tr><td>a &gt; b</td><td>c|d</td></tr></table>", True
    )
    assert text == "| a > b | c/d |\n| --- | --- |"


def test_html_table_to_text_keeps_surrounding_text() -> None:
    from bid_mate.chunking.tables import html_tables_to_text

    table = (
        '앞 글\n<table><tr><th>구분</th><th colspan="2">내용</th></tr>'
        "<tr><td>기간</td><td>24개월<br>이내</td></tr></table>\n뒤 글"
    )
    assert html_tables_to_text(table) == "앞 글\n구분 | 내용\n기간 | 24개월 이내\n뒤 글"
