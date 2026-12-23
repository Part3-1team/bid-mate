"""JSONL 형식의 평가셋을 읽습니다."""

import json
from pathlib import Path
from typing import Any


def load_dataset(path: Path) -> list[dict[str, Any]]:
    """JSONL 파일을 읽어 문항 목록을 반환합니다."""
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def prepare_evaluation_rows(
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """평가셋의 문항 ID, 답안, 대화 순서를 실행용 형식으로 맞춥니다."""
    prepared = []
    seen_ids = set()

    for row in rows:
        item = dict(row)

        # 기존 5문항처럼 실행용 형식이면 그대로 사용합니다.
        if all(key in item for key in ("question_id", "question", "answer", "turn")):
            question_id = str(item["question_id"]).strip()

        # 검수본 형식이면 case_id와 turn_id를 사용합니다.
        else:
            case_id = str(item.get("case_id") or "").strip()
            turn_id = str(item.get("turn_id") or "").strip()
            question = str(item.get("question") or "").strip()
            answer = str(item.get("reviewed_answer") or "").strip()

            if not case_id or not turn_id.isdigit() or int(turn_id) < 1:
                raise ValueError("case_id 또는 turn_id를 확인해 주세요.")

            question_id = f"{case_id}-{turn_id}"

            if not question:
                raise ValueError(f"{question_id}: 질문이 비어 있습니다.")

            if not answer:
                raise ValueError(
                    f"{question_id}: 검수 답변이 비어 있습니다. "
                    "모범 답안 사용 기준을 확인해 주세요."
                )

            item["question_id"] = question_id
            item["answer"] = answer

            if int(turn_id) == 1:
                item["turn"] = "단일"
            else:
                previous_id = f"{case_id}-{int(turn_id) - 1}"
                item["turn"] = f"다중 턴 ({previous_id})"

        if not question_id:
            raise ValueError("question_id가 비어 있습니다.")

        if question_id in seen_ids:
            raise ValueError(f"중복된 question_id입니다: {question_id}")

        seen_ids.add(question_id)
        prepared.append(item)

    return prepared
