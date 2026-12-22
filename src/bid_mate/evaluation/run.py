"""베이스라인으로 평가 문항을 실행하고 결과를 저장합니다."""

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

from bid_mate.config import load_config
from bid_mate.evaluation.dataset import load_dataset
from bid_mate.generation.openai import generate_answer
from bid_mate.pipeline import prepare_index
from bid_mate.retrieval.search import retrieve_documents


def main() -> None:
    parser = argparse.ArgumentParser(description="베이스라인 평가를 실행합니다.")
    parser.add_argument(
        "--resume", type=Path, help="완료 문항을 재사용할 기존 평가 결과"
    )
    args = parser.parse_args()
    previous_results = load_dataset(args.resume) if args.resume else []
    completed = {
        result["question_id"]: result
        for result in previous_results
        if result["status"] == "completed"
    }
    config = load_config(Path("configs/baseline.yaml"))
    rows = load_dataset(Path("data/raw/evaluation/eval_43_questions.jsonl"))
    store = prepare_index(config)
    results = []

    for item in rows:
        question_id = item["question_id"]
        question = item["question"]

        if question_id in completed:
            results.append(completed[question_id])
            continue

        previous = re.search(r"\(([^)]+)\)", item["turn"])
        search_query = question
        generation_question = question
        if previous:
            prior_id = previous.group(1)
            prior = completed.get(prior_id)
            if prior is None:
                raise ValueError(f"이전 대화 결과가 없습니다: {prior_id}")
            search_query = f"{prior['question']} {question}"
            generation_question = (
                f"이전 질문: {prior['question']}\n"
                f"이전 답변: {prior['response']}\n"
                f"후속 질문: {question}"
            )

        hits = retrieve_documents(search_query, store, config)["hits"]
        answer = generate_answer(generation_question, hits, config)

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

    output_dir = Path("outputs")
    output_dir.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    output_path = output_dir / f"evaluation_{timestamp}.jsonl"

    with output_path.open("x", encoding="utf-8") as file:
        for result in results:
            file.write(json.dumps(result, ensure_ascii=False) + "\n")

    print("\n결과 저장:", output_path)


if __name__ == "__main__":
    main()
