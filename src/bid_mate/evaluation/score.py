"""저장된 평가 결과를 간단한 규칙으로 채점합니다."""

import argparse
from pathlib import Path

from bid_mate.evaluation.dataset import load_dataset
from bid_mate.evaluation.run import load_evaluation_config


def score_result(item: dict, result: dict) -> dict:
    """한 문항의 문서 검색과 핵심 값 포함 여부를 확인합니다."""
    if result["status"] == "skipped":
        return {
            "question_id": item["question_id"],
            "status": "skipped",
        }

    expected_sources = [
        name.strip() for name in item["source_files"].split(";") if name.strip()
    ]
    actual_sources = result["sources"]

    if expected_sources:
        found_count = sum(
            any(source.startswith(name + ",") for source in actual_sources)
            for name in expected_sources
        )
        source_recall = found_count / len(expected_sources)
    else:
        source_recall = None

    key_values = [
        field.split("=", 1)[1].strip()
        for field in item["key_fields"].split(";")
        if "=" in field
    ]

    def normalize(text: str) -> str:
        return text.replace(",", "").replace(" ", "")

    if key_values:
        response = normalize(result["response"])
        key_field_match = all(normalize(value) in response for value in key_values)
    else:
        key_field_match = None

    return {
        "question_id": item["question_id"],
        "status": "completed",
        "source_recall": source_recall,
        "key_field_match": key_field_match,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="평가 결과를 채점합니다.")
    parser.add_argument("result_path", type=Path, help="채점할 JSONL 결과 파일")
    args = parser.parse_args()
    result_path = args.result_path
    # 평가 실행과 같은 평가셋을 쓰도록 configs/evaluation.yaml에서 경로를 읽습니다.
    dataset_path = load_evaluation_config()["evaluation"]["dataset_path"]

    dataset = load_dataset(dataset_path)
    results = load_dataset(result_path)
    items_by_id = {item["question_id"]: item for item in dataset}

    for result in results:
        item = items_by_id[result["question_id"]]
        print(score_result(item, result))


if __name__ == "__main__":
    main()
