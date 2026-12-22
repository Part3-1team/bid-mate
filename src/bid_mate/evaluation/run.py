"""베이스라인으로 평가 문항을 실행하고 결과를 저장합니다."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from bid_mate.config import ROOT, load_config
from bid_mate.evaluation.dataset import load_dataset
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


def main() -> None:
    config = load_evaluation_config()
    evaluation = config["evaluation"]
    dataset_path = evaluation["dataset_path"]
    if not dataset_path.is_file():
        raise FileNotFoundError(f"평가셋을 찾을 수 없습니다: {dataset_path}")

    rows = load_dataset(dataset_path)
    print("설정 파일:", config["config_file"])
    print("평가셋:", dataset_path)
    store = prepare_index(config)
    results = []

    for item in rows:
        question_id = item["question_id"]
        question = item["question"]

        if "다중 턴" in item["turn"]:
            results.append(
                {
                    "question_id": question_id,
                    "question": question,
                    "status": "skipped",
                    "reason": "대화 기록 미지원",
                }
            )
            print(f"\n{question_id}: 건너뜀 (대화 기록 미지원)")
            continue

        # CLI와 같은 검색·생성 흐름을 쓰고, 실행 기록도 outputs/runs.jsonl에 남깁니다.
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
