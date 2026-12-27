"""저장된 JSONL 평가 결과를 문항별 지표와 연결합니다."""

import unicodedata
from pathlib import Path
from typing import Any

from bid_mate.evaluation.score import is_refusal, parse_source_files, score_result


def _file_key(value: str) -> str:
    return unicodedata.normalize("NFC", Path(str(value).strip()).name)


def evaluate_records(
    dataset: list[dict[str, Any]], results: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """문항과 결과를 ID로 연결하고 저장된 정보로 기본 지표를 계산합니다."""
    items = {item["question_id"]: item for item in dataset}
    if len(items) != len(dataset):
        raise ValueError("평가셋에 중복된 question_id가 있습니다.")
    seen = set()
    evaluated = []
    for result in results:
        qid = result["question_id"]
        if qid in seen:
            raise ValueError(f"결과에 중복된 question_id가 있습니다: {qid}")
        seen.add(qid)
        if qid not in items:
            raise ValueError(f"평가셋에 없는 question_id입니다: {qid}")
        item = items[qid]
        if (
            result.get("question") is not None
            and result["question"] != item["question"]
        ):
            raise ValueError(f"평가셋과 질문이 다릅니다: {qid}")
        status = result.get("status")
        if status not in {"completed", "skipped", "failed"}:
            raise ValueError(f"알 수 없는 실행 상태입니다: {qid}: {status}")
        usage = result.get("usage") or {}
        row = {
            **result,
            "question_id": qid,
            "question": item["question"],
            "reference": item.get("answer"),
            "source_files": item.get("source_files", ""),
            "key_fields": item.get("key_fields", ""),
            "expected_behavior": item.get("expected_behavior"),
            "question_type": item.get("question_type", ""),
            "turn": item.get("turn", ""),
            "latency": result.get("latency"),
            "input_tokens": result.get("input_tokens", usage.get("input_tokens")),
            "output_tokens": result.get("output_tokens", usage.get("output_tokens")),
            "source_recall": None,
            "key_field_match": None,
            "key_field_recall": None,
            "mrr": None,
            "abstention_ok": None,
            "actual_behavior": None,
            "evidence_recall": None,
            "evidence_hit": None,
            "evidence_mrr": None,
        }
        if status == "completed":
            if "response" not in result or "sources" not in result:
                raise ValueError(f"답변 또는 출처가 없습니다: {qid}")
            gold = {
                _file_key(name)
                for name in parse_source_files(row["source_files"] or "")
            }
            score = score_result(
                {
                    **item,
                    "source_files": row["source_files"] or "",
                    "key_fields": row["key_fields"] or "",
                },
                result,
            )
            row.update(score)
            ranked = result.get("ranked_sources")
            if gold and ranked is not None:
                row["mrr"] = next(
                    (
                        1 / rank
                        for rank, name in enumerate(ranked, 1)
                        if _file_key(name) in gold
                    ),
                    0.0,
                )
            if row["expected_behavior"] in {"답변", "거절"}:
                row["abstention_ok"] = float(
                    row["actual_behavior"] == row["expected_behavior"]
                )
        evaluated.append(row)
    return evaluated


async def score_with_ragas(
    rows: list[dict[str, Any]], model: str
) -> list[dict[str, Any]]:
    """완료된 결과에 선택적으로 RAGAS 점수를 추가합니다. API 비용이 발생합니다."""
    from openai import AsyncOpenAI
    from ragas.llms import llm_factory
    from ragas.metrics.collections import FactualCorrectness, Faithfulness

    judge = llm_factory(model, client=AsyncOpenAI(), max_tokens=4096)
    factual = FactualCorrectness(llm=judge)
    faithfulness = Faithfulness(llm=judge)
    scored = []
    for row in rows:
        item = {**row, "factual_correctness": None, "faithfulness": None}
        if item["status"] == "completed":
            if item.get("reference") and item.get("expected_behavior") != "거절":
                value = await factual.ascore(
                    response=item["response"], reference=item["reference"]
                )
                item["factual_correctness"] = value.value
            if item.get("contexts") and not is_refusal(item["response"]):
                value = await faithfulness.ascore(
                    user_input=item["question"],
                    response=item["response"],
                    retrieved_contexts=item["contexts"],
                )
                item["faithfulness"] = value.value
        scored.append(item)
    return scored
