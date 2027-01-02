"""R11 탐색 실험: 찾은 청크의 앞뒤 청크를 함께 넘기면 근거를 더 찾는지 확인합니다 (채택하지 않음).

비교가 공정하도록 글자 수가 비슷해질 만큼 청크 수만 늘린 결과(top_k)와 나란히 봅니다.
사용: python scripts/exp_r11_neighbors.py <데이터가 있는 저장소> <결과 JSON>
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv

from bid_mate.config import load_config
from bid_mate.embedding.openai import create_embeddings
from bid_mate.evaluation.dataset import load_dataset, prepare_evaluation_rows
from bid_mate.evaluation.score import parse_evidence_quotes, score_evidence
from bid_mate.pipeline import rewrite_follow_up
from bid_mate.retrieval.index import load_index
from bid_mate.retrieval.search import retrieve_documents

data_root, out = Path(sys.argv[1]), Path(sys.argv[2])
load_dotenv(data_root / ".env")
here = Path(__file__).resolve().parents[1]
config = load_config(here / "configs/experiments/ret_r7_both_names.yaml")
store = load_index(data_root / "data/index/51054c25eef3", create_embeddings(config))
rows = prepare_evaluation_rows(
    load_dataset(data_root / "data/raw/evaluation/answer_review_v3_final.jsonl")
)

# 문서별 청크 순서. chunk_id는 `문서명__0001` 형식입니다.
order = defaultdict(list)
for doc in store.docstore._dict.values():
    order[doc.metadata["document_id"]].append(
        (int(doc.metadata["chunk_id"].rsplit("__", 1)[1]), doc.page_content)
    )
texts = {name: dict(items) for name, items in order.items()}


def expand(hits, window):
    """순위 순서를 지키며 각 청크를 앞뒤 청크와 함께 담습니다. 겹치면 한 번만 담습니다."""
    seen, result = set(), []
    for hit in hits:
        name, number = hit["chunk_id"].rsplit("__", 1)
        for near in range(int(number) - window, int(number) + window + 1):
            if near in texts[name] and (name, near) not in seen:
                seen.add((name, near))
                result.append(texts[name][near])
    return result


# 질문 재작성은 실행마다 달라질 수 있어 한 번만 하고 모든 조건에서 같은 질문을 씁니다.
questions = {r["question_id"]: r["question"] for r in rows}
ranked = {}
wide = {**config, "retrieval": {**config["retrieval"], "top_k": 40}}
for row in rows:
    history = None
    if "(" in row["turn"]:
        history = (questions[row["turn"].split("(")[1].rstrip(")")], "")
    rewrite = rewrite_follow_up(row["question"], history, config)
    query = rewrite["query"] if rewrite else row["question"]
    ranked[row["question_id"]] = {
        k: retrieve_documents(
            query, store, {**wide, "retrieval": {**wide["retrieval"], "top_k": k}}
        )["hits"]
        for k in (5, 7, 10, 15, 20, 25, 30)
    }

conditions = {f"top{k}": (k, 0) for k in (10, 15, 20, 25, 30)}
conditions |= {"top5+앞뒤1": (5, 1), "top7+앞뒤1": (7, 1), "top10+앞뒤1": (10, 1)}
report = {}
for name, (k, window) in conditions.items():
    scores = {}
    for row in rows:
        quotes = parse_evidence_quotes(row, True)
        if row.get("llm_answerability") == "답변 불가" or not quotes:
            continue
        hits = ranked[row["question_id"]][k]
        contexts = expand(hits, window) if window else [h["text"] for h in hits]
        scores[row["question_id"]] = {
            **score_evidence(quotes, contexts, True),
            "chunks": len(contexts),
            "chars": sum(map(len, contexts)),
            "type": row.get("question_type"),
        }
    report[name] = scores
    n = len(scores)
    mean = {
        key: sum(s[key] for s in scores.values()) / n
        for key in ("evidence_recall", "evidence_mrr", "chunks", "chars")
    }
    print(name, n, {key: round(value, 3) for key, value in mean.items()})
out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
