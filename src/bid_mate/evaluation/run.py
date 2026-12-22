"""베이스라인으로 평가 문항을 실행하고 결과를 저장합니다."""

import json
from datetime import datetime
from pathlib import Path

from bid_mate.config import load_config
from bid_mate.evaluation.dataset import load_dataset
from bid_mate.generation.openai import generate_answer
from bid_mate.pipeline import prepare_index
from bid_mate.retrieval.search import retrieve_documents


def main() -> None:
    config = load_config(Path("configs/evaluation.yaml"))
    rows = load_dataset(Path("data/raw/evaluation/eval_5_questions.jsonl"))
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

        hits = retrieve_documents(question, store, config)["hits"]
        answer = generate_answer(question, hits, config)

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
