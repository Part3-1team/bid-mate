"""평가셋의 정답 근거를 검색 결과(hits) 형식으로 바꿉니다. API를 호출하지 않습니다."""

import json
import re
from typing import Any

PAGE = re.compile(r"페이지\s*(\d+)")
SECTION = re.compile(r"섹션\s*(\d+)")


def _read_list(value: Any) -> list[Any]:
    """평가셋 칸의 JSON 목록 글자를 목록으로 읽습니다. 비어 있으면 빈 목록입니다."""
    if isinstance(value, str):
        return json.loads(value) if value.strip() else []
    return value or []


def _select_evidence(item: dict[str, Any]) -> list[dict[str, Any]]:
    """검수 근거를 쓰고, 없으면 원문 일치가 확인된 LLM 근거를 씁니다.

    채점의 `score.parse_evidence_quotes`와 같은 기준입니다. score.py가 run.py를
    불러오므로 순환 import를 피하려고 따로 두었고, 같은지는 테스트로 확인합니다.
    """
    evidence = [
        entry
        for entry in _read_list(item.get("reviewed_evidence"))
        if isinstance(entry, dict)
    ]
    return evidence or [
        entry
        for entry in _read_list(item.get("llm_evidence"))
        if isinstance(entry, dict) and entry.get("quote_matches_original", True)
    ]


def _location_metadata(location: Any) -> dict[str, int]:
    """'PDF 페이지 4'는 page 3(0부터), 'HWP 섹션 2'는 section 2(1부터)로 바꿉니다."""
    text = str(location or "")
    if match := SECTION.search(text):
        return {"section": int(match[1])}
    if match := PAGE.search(text):
        return {"page": int(match[1]) - 1}
    return {}


def build_oracle_hits(item: dict[str, Any]) -> list[dict[str, Any]]:
    """한 문항의 정답 근거를 `retrieve_documents`의 hits와 같은 형식으로 만듭니다.

    근거가 없는 답변 불가 문항은 빈 목록입니다. 답변해야 하는 문항에 근거가 없으면
    검색 실패처럼 채점되지 않도록 오류로 알립니다.
    """
    question_id = item["question_id"]
    hits = []
    seen = set()
    try:
        evidence = _select_evidence(item)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"{question_id}: 정답 근거 칸이 JSON 목록 형식이 아닙니다."
        ) from error
    for entry in evidence:
        text = str(entry.get("quote") or "").strip()
        source = str(entry.get("source_file") or "").strip()
        if not text:
            continue
        if not source:
            raise ValueError(f"{question_id}: 정답 근거에 source_file이 없습니다.")
        if (source, text) in seen:
            continue
        seen.add((source, text))
        rank = len(hits) + 1
        hits.append(
            {
                "rank": rank,
                "chunk_id": f"oracle-{question_id}-{rank}",
                "document_id": source,
                "text": text,
                # 검색하지 않았으므로 점수는 의미가 없습니다.
                "score": 0.0,
                "metadata": {
                    "source": source,
                    **_location_metadata(entry.get("location")),
                },
            }
        )

    unanswerable = (
        item.get("llm_answerability") == "답변 불가"
        or item.get("expected_behavior") == "거절"
    )
    if not hits and not unanswerable:
        raise ValueError(
            f"{question_id}: 답변해야 하는 문항인데 평가셋에 정답 근거가 없습니다."
        )
    return hits
