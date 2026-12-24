"""저장된 평가 결과를 간단한 규칙으로 채점합니다."""

import argparse
import json
from pathlib import Path

from bid_mate.evaluation.dataset import load_dataset, prepare_evaluation_rows
from bid_mate.evaluation.run import load_evaluation_config


def parse_source_files(value: str | list[str]) -> list[str]:
    """정답 문서 목록을 읽습니다.

    검수본은 JSON 목록 글자('["a.pdf", "b.hwp"]'), 기존 평가셋은 'a.pdf;b.hwp' 형식입니다.
    """
    if isinstance(value, list):
        names = value
    elif value.strip().startswith("["):
        names = json.loads(value)
    else:
        names = value.split(";")
    return [name.strip() for name in names if name.strip()]


def score_result(item: dict, result: dict) -> dict:
    """한 문항의 문서 검색과 핵심 값 포함 여부를 확인합니다."""
    if result["status"] == "skipped":
        return {
            "question_id": item["question_id"],
            "status": "skipped",
        }

    expected_sources = parse_source_files(item["source_files"])
    actual_sources = result["sources"]

    if expected_sources:
        found_count = sum(
            any(source.startswith(name + ",") for source in actual_sources)
            for name in expected_sources
        )
        source_recall = found_count / len(expected_sources)
    else:
        source_recall = None

    # 핵심값은 '이름=값;이름=값' 형식이고, 값에 '|'로 대체 표현을 나열할 수 있습니다.
    key_values = [
        [option.strip() for option in field.split("=", 1)[1].split("|")]
        for field in item["key_fields"].split(";")
        if "=" in field
    ]
    key_values = [[option for option in options if option] for options in key_values]
    key_values = [options for options in key_values if options]

    def normalize(text: str) -> str:
        return text.replace(",", "").replace(" ", "")

    if key_values:
        response = normalize(result["response"])
        # 핵심값마다 대체 표현 중 하나라도 답변에 있으면 맞힌 것으로 봅니다.
        hits = [
            any(normalize(option) in response for option in options)
            for options in key_values
        ]
        # match: 모두 맞혀야 True (0/1 기준), recall: 맞힌 핵심값 비율 (0~1 부분 점수)
        key_field_match = all(hits)
        key_field_recall = sum(hits) / len(hits)
    else:
        # 핵심값이 없는 문항은 채점 대상이 아니므로 0이 아니라 None입니다.
        key_field_match = None
        key_field_recall = None

    return {
        "question_id": item["question_id"],
        "status": "completed",
        "source_recall": source_recall,
        "key_field_match": key_field_match,
        "key_field_recall": key_field_recall,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="평가 결과를 채점합니다.")
    parser.add_argument("result_path", type=Path, help="채점할 JSONL 결과 파일")
    args = parser.parse_args()
    result_path = args.result_path
    # 평가 실행과 같은 평가셋을 쓰도록 configs/evaluation.yaml에서 경로를 읽습니다.
    dataset_path = load_evaluation_config()["evaluation"]["dataset_path"]

    # run.py와 같은 방식으로 검수본 형식(case_id, turn_id)을 실행용 문항으로 바꿉니다.
    dataset = prepare_evaluation_rows(load_dataset(dataset_path))
    results = load_dataset(result_path)
    items_by_id = {item["question_id"]: item for item in dataset}

    for result in results:
        item = items_by_id[result["question_id"]]
        print(score_result(item, result))


if __name__ == "__main__":
    main()
