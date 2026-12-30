"""청킹 전에 파싱 결과의 HTML 표를 정리합니다.

새 파서는 병합 셀이 있는 표를 HTML(`<td colspan="2">`)로 내보냅니다. 정보를 잃지 않는 형식이지만,
청킹이 태그까지 글자로 세서 청크에 담기는 내용이 줄고(V1 문서 기준 글자의 약 30%) 임베딩도 흐려집니다.
설정 `chunking.html_tables`로 자르기 전에 표를 바꿉니다.

- `text`: 행마다 `셀 | 셀` 한 줄
- `markdown`: Markdown 표(`| 셀 | 셀 |` + 첫 행 아래 구분 줄)

병합 정보(colspan·rowspan)는 버리고 셀 글자만 남깁니다.
"""

import html
import re
from typing import Any

HTML_TABLE_MODES = ("text", "markdown")


def html_tables_to_text(text: str, markdown: bool = False) -> str:
    """글 안의 HTML 표를 `셀 | 셀` 줄(또는 Markdown 표)로 바꿉니다."""

    def convert(match: re.Match) -> str:
        rows = []
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", match.group(0), flags=re.DOTALL):
            cells = [
                " ".join(re.sub(r"<[^>]+>", " ", cell).split())
                for cell in re.findall(
                    r"<t[dh][^>]*>(.*?)</t[dh]>", row, flags=re.DOTALL
                )
            ]
            if not any(cells):
                continue
            if markdown:
                cells = [html.unescape(cell).replace("|", "/") for cell in cells]
                rows.append("| " + " | ".join(cells) + " |")
            else:
                rows.append(" | ".join(cells))
        if markdown and rows:
            width = rows[0].count("|") - 1
            rows.insert(1, "|" + " --- |" * max(width, 1))
        return "\n".join(rows)

    text = re.sub(r"<table.*?</table>", convert, text, flags=re.DOTALL)
    text = re.sub(r"<br\s*/?>", "\n", text)
    return re.sub(r"</?u>", "", text)


def convert_html_tables(
    documents: list[dict[str, Any]], mode: str | None
) -> list[dict[str, Any]]:
    """설정값(mode)에 따라 문서들의 HTML 표를 바꿉니다. 값이 없으면 그대로 반환합니다."""
    if not mode:
        return documents
    if mode not in HTML_TABLE_MODES:
        raise ValueError(
            f"chunking.html_tables는 {HTML_TABLE_MODES} 중 하나여야 합니다."
        )
    markdown = mode == "markdown"
    return [
        {**doc, "text": html_tables_to_text(doc["text"], markdown)} for doc in documents
    ]
