"""저장된 평가 결과를 간단한 규칙으로 채점합니다."""

import argparse
import json
import unicodedata
from pathlib import Path
from typing import Any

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


def _json_list(value: Any) -> list:
    """평가셋 칸의 JSON 목록 글자를 목록으로 읽습니다. 비어 있으면 빈 목록입니다."""
    if isinstance(value, list):
        return value
    if not isinstance(value, str) or not value.strip():
        return []
    return json.loads(value)


def normalize_for_match(text: str) -> str:
    """근거 포함 판정용으로 유니코드 형태를 맞추고 공백·줄바꿈을 모두 없앱니다.

    파서마다 다른 줄바꿈·띄어쓰기 차이로 근거를 놓치지 않게 하기 위함이며,
    청킹 실험 노트북(02_chunking_experiment)과 같은 기준입니다.
    """
    return "".join(unicodedata.normalize("NFKC", str(text)).split())


def parse_evidence_quotes(item: dict) -> list[str]:
    """채점에 쓸 정답 근거 문장을 읽습니다.

    검수 근거(reviewed_evidence)가 있으면 그것을 쓰고, 없으면 원문과 일치가
    확인된(quote_matches_original) LLM 근거(llm_evidence)만 씁니다.
    """
    evidence = [
        entry
        for entry in _json_list(item.get("reviewed_evidence"))
        if isinstance(entry, dict)
    ]
    if not evidence:
        evidence = [
            entry
            for entry in _json_list(item.get("llm_evidence"))
            if isinstance(entry, dict) and entry.get("quote_matches_original", True)
        ]

    quotes = []
    for entry in evidence:
        quote = normalize_for_match(entry.get("quote") or "")
        if quote and quote not in quotes:
            quotes.append(quote)
    return quotes


def score_evidence(quotes: list[str], contexts: list[str]) -> dict:
    """검색된 청크(순위순)에 정답 근거 문장이 들어 있는지로 근거 지표를 계산합니다.

    - evidence_recall: 검색된 근거 문장 수 / 전체 근거 문장 수
    - evidence_hit: 근거 문장이 하나라도 검색됐는지
    - evidence_mrr: 근거 문장이 처음 들어 있는 청크 순위의 역수 (없으면 0)
    근거 문장이 청크 경계에서 잘리면 찾지 못한 것으로 셉니다.
    """
    texts = [normalize_for_match(context) for context in contexts]
    found = [quote for quote in quotes if any(quote in text for text in texts)]
    first_rank = next(
        (
            rank
            for rank, text in enumerate(texts, start=1)
            if any(quote in text for quote in quotes)
        ),
        None,
    )
    return {
        "evidence_recall": len(found) / len(quotes),
        "evidence_hit": bool(found),
        "evidence_mrr": 1 / first_rank if first_rank else 0.0,
    }


def score_result(item: dict, result: dict) -> dict:
    """한 문항의 문서 검색, 근거 검색과 핵심 값 포함 여부를 확인합니다."""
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

    # 답변 불가 문항, 근거가 없는 문항, 검색 청크를 저장하지 않은 결과는 채점하지 않습니다.
    quotes = parse_evidence_quotes(item)
    contexts = result.get("contexts")
    if item.get("llm_answerability") != "답변 불가" and quotes and contexts:
        evidence_scores = score_evidence(quotes, contexts)
    else:
        evidence_scores = {
            "evidence_recall": None,
            "evidence_hit": None,
            "evidence_mrr": None,
        }

    return {
        "question_id": item["question_id"],
        "status": "completed",
        "source_recall": source_recall,
        "key_field_match": key_field_match,
        "key_field_recall": key_field_recall,
        **evidence_scores,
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
