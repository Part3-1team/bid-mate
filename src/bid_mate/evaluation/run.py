"""베이스라인으로 평가 문항을 실행하고 결과를 저장합니다."""

import argparse
import hashlib
import re
from pathlib import Path
from typing import Any

from bid_mate.config import ROOT, load_config, should_save_results
from bid_mate.evaluation.dataset import load_dataset, prepare_evaluation_rows
from bid_mate.generation.cost import estimate_cost
from bid_mate.pipeline import answer_question, prepare_index
from bid_mate.run_records import append_record, create_run_file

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
    parser.add_argument("--config", type=Path, help="평가 설정 대신 쓸 설정 파일")
    parser.add_argument("--dataset", type=Path, help="설정 대신 쓸 평가셋 JSONL 파일")
    args = parser.parse_args(argv)
    previous_results = load_dataset(args.resume) if args.resume else []
    completed = {
        result["question_id"]: result
        for result in previous_results
        if result["status"] == "completed"
    }
    config = (
        load_evaluation_config(args.config) if args.config else load_evaluation_config()
    )
    save_results = should_save_results(config)
    evaluation = config["evaluation"]
    dataset_path = args.dataset or evaluation["dataset_path"]
    if not dataset_path.is_file():
        raise FileNotFoundError(f"평가셋을 찾을 수 없습니다: {dataset_path}")

    rows = prepare_evaluation_rows(load_dataset(dataset_path))
    """평가셋 원본 함수 사용 가능하도록 내용 변경"""
    dataset_sha256 = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    print("설정 파일:", config["config_file"])
    print("평가셋:", dataset_path)
    store = prepare_index(config)
    run_path = (
        create_run_file(evaluation["output_dir"] / "runs") if save_results else None
    )
    if run_path:
        print("결과 저장:", run_path)

    for item in rows:
        question_id = item["question_id"]
        question = item["question"]

        if question_id in completed:
            if run_path:
                append_record(run_path, completed[question_id])
            continue

        try:
            previous = re.search(r"\(([^)]+)\)", item["turn"])
            history = None
            if previous:
                prior_id = previous.group(1)
                prior = completed.get(prior_id)
                if prior is None:
                    raise ValueError(f"이전 대화 결과가 없습니다: {prior_id}")
                history = (prior["question"], prior["response"])
            answer = answer_question(
                question,
                store,
                config,
                history=history,
                include_details=save_results,
                record=False,
            )
        except Exception as error:
            if run_path:
                append_record(
                    run_path,
                    {
                        "question_id": question_id,
                        "question": question,
                        "status": "failed",
                        "error_type": type(error).__name__,
                    },
                )
            raise

        result = {
            "question_id": question_id,
            "question": question,
            "reference": item["answer"],
            "response": answer["answer"],
            "sources": answer["sources"],
            "status": "completed",
        }

        if save_results:
            result.update(
                {
                    "contexts": answer["contexts"],
                    "ranked_sources": answer["ranked_sources"],
                    "latency": answer["latency"],
                    "generation_seconds": answer["seconds"],
                    "usage": answer["usage"],
                    "cost_usd": estimate_cost(answer["usage"], config["generation"]),
                    "settings": {
                        name: config[name]
                        for name in ("chunking", "embedding", "retrieval", "generation")
                    },
                    "selected_files": config["data"].get("selected_files") or [],
                    "config_file": config["config_file"],
                    "dataset": {"name": dataset_path.name, "sha256": dataset_sha256},
                }
            )

            for name in ("citations", "refused", "missing"):
                if name in answer:
                    result[name] = answer[name]

        completed[question_id] = result
        if run_path:
            append_record(run_path, result)

        print(f"\n[{question_id}] {question}")
        print("모범 답안:", item["answer"])
        print("생성 답변:", answer["answer"])
        print("검색된 출처:", *answer["sources"], sep="\n")

    if not save_results:
        print("\n실행 결과를 저장하지 않았습니다.")
        return

    print("\n결과 저장:", run_path)


if __name__ == "__main__":
    main()
