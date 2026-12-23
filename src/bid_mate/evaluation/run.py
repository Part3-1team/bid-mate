"""베이스라인으로 평가 문항을 실행하고 결과를 저장합니다."""

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from bid_mate.config import ROOT, load_config
from bid_mate.evaluation.dataset import load_dataset, prepare_evaluation_rows
from bid_mate.pipeline import answer_question, prepare_index

EVALUATION_CONFIG = ROOT / "configs" / "evaluation.yaml"


def load_evaluation_config(path: Path = EVALUATION_CONFIG) -> dict[str, Any]:
    """평가 설정을 읽고 평가셋·결과 경로를 저장소 루트 기준으로 바꿉니다."""
    config = load_config(path)
    evaluation = config.get("evaluation")
    if not evaluation or not evaluation.get("dataset_path"):
        raise ValueError("설정에 evaluation.dataset_path가 없습니다.")
    for name, default in (("dataset_path", None), ("output_dir", "outputs")):
        value = Path(evaluation.get(name) or default)
        evaluation[name] = value if value.is_absolute() else ROOT / value
    return config


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="베이스라인 평가를 실행합니다.")
    parser.add_argument(
        "--resume", type=Path, help="완료 문항을 재사용할 기존 평가 결과"
    )
    args = parser.parse_args(argv)
    previous_results = load_dataset(args.resume) if args.resume else []
    completed = {
        result["question_id"]: result
        for result in previous_results
        if result["status"] == "completed"
    }
    config = load_evaluation_config()
    evaluation = config["evaluation"]
    dataset_path = evaluation["dataset_path"]
    if not dataset_path.is_file():
        raise FileNotFoundError(f"평가셋을 찾을 수 없습니다: {dataset_path}")

    rows = prepare_evaluation_rows(load_dataset(dataset_path))
    """평가셋 원본 함수 사용 가능하도록 내용 변경"""
    print("설정 파일:", config["config_file"])
    print("평가셋:", dataset_path)
    store = prepare_index(config)
    results = []

    for item in rows:
        question_id = item["question_id"]
        question = item["question"]

        if question_id in completed:
            results.append(completed[question_id])
            continue

        previous = re.search(r"\(([^)]+)\)", item["turn"])
        if previous:
            prior_id = previous.group(1)
            prior = completed.get(prior_id)
            if prior is None:
                raise ValueError(f"이전 대화 결과가 없습니다: {prior_id}")
            answer = answer_question(
                question,
                store,
                config,
                history=(prior["question"], prior["response"]),
            )
        else:
            answer = answer_question(question, store, config)

        results.append(
            {
                "question_id": question_id,
                "question": question,
                "reference": item["answer"],
                "response": answer["answer"],
                "sources": answer["sources"],
                "status": "completed",
            }
        )

        completed[question_id] = results[-1]

        print(f"\n[{question_id}] {question}")
        print("모범 답안:", item["answer"])
        print("생성 답변:", answer["answer"])
        print("검색된 출처:", *answer["sources"], sep="\n")

    output_dir = evaluation["output_dir"]
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    output_path = output_dir / f"evaluation_{timestamp}.jsonl"

    with output_path.open("x", encoding="utf-8") as file:
        for result in results:
            file.write(json.dumps(result, ensure_ascii=False) + "\n")

    print("\n결과 저장:", output_path)


if __name__ == "__main__":
    main()
