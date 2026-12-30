"""저장된 평가 결과를 간단한 규칙으로 채점합니다."""

import argparse
import html
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from bid_mate.evaluation.check_answer import check_answer
from bid_mate.evaluation.dataset import load_dataset, prepare_evaluation_rows
from bid_mate.evaluation.key_fields import score_key_fields
from bid_mate.evaluation.run import RETRIEVAL_ONLY_MODE, load_evaluation_config
from bid_mate.generation.citations import CITATION

# 생성 프롬프트의 고정 거절 문구도 보류 신호로 인식합니다.
REFUSAL_PREFIXES = (
    "문서에서 찾을 수 없습니다",
    "검색 결과가 없어 확인할 수 없습니다",
    "확인할 수 없습니다",
    "제공된 문서에서 확인할 수 없습니다",
    "제공된 문서만으로는 확인할 수 없습니다",
    "제공된 문서에는 관련 정보가 없습니다",
    "제공된 문서에 해당 정보가 없습니다",
    "제공된 문서에는 해당 정보가 없습니다",
)

UNAVAILABLE = re.compile(
    r"(?:확인|파악|판단|특정|답변|비교|정리|찾을)\s*(?:할\s*)?수\s*없"
    r"|(?:확인|제공|기재|명시|제시|포함|언급|공개)\s*(?:되|되어\s*있)지\s*않"
    r"|(?:정보|내용|근거|자료|문서|발췌문)(?:가|이|에는|에)?\s*없"
    r"|확인\s*불가|알\s*수\s*없|모르겠습니다"
)
PARTIAL_SCOPE = re.compile(
    r"일부(?:만|는|를)?\s*확인|일부만|그\s*부분|나머지"
    r"|확인(?:되|할 수 있)(?:지만|으나)|확인(?:되는|된)\s*(?:내용|사항|항목)"
)
ANSWER_BLOCK = re.compile(r"^(?:[-+]\s+|\d+[.)]\s+)")
TABLE_SEPARATOR = re.compile(r"\|[|:\-\s]+\|")
# 새 파싱(HWP v2·PDF 15차)의 표·제목 기호. 근거 채점에서 strip_markup을 켜면 뺍니다.
# `<보고서>`처럼 꺾쇠를 쓴 본문까지 지우지 않도록 파서가 쓰는 태그 이름만 적습니다.
HTML_TAG = re.compile(
    r"</?(?:table|thead|tbody|tr|td|th|br|u|sub|sup)(?:\s[^<>]*)?/?>", re.IGNORECASE
)
MARKUP_SYMBOLS = re.compile(r"\*\*|[|#<>]")

# 평가셋 문항을 묶는 필드입니다. 예: 기존 문항 "v1", 추가 문항 "v2_added".
SUBSET_FIELD = "subset"
ALL_SUBSETS = "전체"
UNASSIGNED_SUBSET = "미지정"

# 검수본의 답변 가능 여부 → 챗봇이 해야 할 행동.
# '부분 답변 가능'과 '확인 필요'는 문서에 있는 만큼 답해야 하므로 '답변'으로 봅니다.
BEHAVIOR_BY_ANSWERABILITY = {
    "답변 가능": "답변",
    "부분 답변 가능": "답변",
    "확인 필요": "답변",
    "답변 불가": "거절",
}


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


def normalize_for_match(text: str, strip_markup: bool = False) -> str:
    """근거 포함 판정용으로 유니코드 형태를 맞추고 공백·줄바꿈을 모두 없앱니다.

    파서마다 다른 줄바꿈·띄어쓰기 차이로 근거를 놓치지 않게 하기 위함이며,
    청킹 실험 노트북(02_chunking_experiment)과 같은 기준입니다.
    `strip_markup`이면 표·제목 기호(HTML 태그, `|`, `#`, `**`)도 뺍니다. 정답 근거는
    표가 줄글로 풀린 이전 파싱에서 뽑아서, 기호가 끼면 같은 내용도 못 찾기 때문입니다.
    새 파싱은 본문의 `<`, `>`, `&`를 `&lt;`처럼 저장하기도 해서, 태그를 뺀 뒤 원래
    글자로 되돌리고 꺾쇠는 양쪽에서 모두 뺍니다.
    """
    text = unicodedata.normalize("NFKC", str(text))
    if strip_markup:
        text = MARKUP_SYMBOLS.sub("", html.unescape(HTML_TAG.sub("", text)))
    return "".join(text.split())


def parse_evidence_quotes(item: dict, strip_markup: bool = False) -> list[str]:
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
        quote = normalize_for_match(entry.get("quote") or "", strip_markup)
        if quote and quote not in quotes:
            quotes.append(quote)
    return quotes


def score_evidence(
    quotes: list[str], contexts: list[str], strip_markup: bool = False
) -> dict:
    """검색된 청크(순위순)에 정답 근거 문장이 들어 있는지로 근거 지표를 계산합니다.

    - evidence_recall: 검색된 근거 문장 수 / 전체 근거 문장 수
    - evidence_hit: 근거 문장이 하나라도 검색됐는지
    - evidence_mrr: 근거 문장이 처음 들어 있는 청크 순위의 역수 (없으면 0)
    근거 문장이 청크 경계에서 잘리면 찾지 못한 것으로 셉니다.
    """
    texts = [normalize_for_match(context, strip_markup) for context in contexts]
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


def classify_abstention(response: Any, status: str | None = None) -> str:
    """응답의 보류 범위를 판별하고 실행 실패와 빈 응답을 따로 표시합니다."""
    if status not in (None, "completed"):
        return "실행 실패" if status != "skipped" else "실행 제외"
    if not isinstance(response, str) or not response.strip():
        return "빈 응답"

    # "…입니다.[1] …없습니다."처럼 마침표에 인용 번호가 붙으면 두 문장이 하나로 읽혀
    # 부분 답변이 거절로 분류됩니다. 문장을 나누기 전에 번호를 빈칸으로 바꿉니다.
    text = CITATION.sub(" ", response)
    text = re.sub(r"【[^】]*】", "", text).replace("*", "")
    text = re.sub(r"(?m)^\s*출처\s*:.*$", "", text).strip()
    if not text:
        return "빈 응답"
    clauses = [
        clause.strip()
        for clause in re.split(r"(?<=[.!?。])\s+|\n+|,\s*(?=다만\s)", text)
        if clause.strip() and not clause.lstrip().startswith("#")
    ]
    limitations = [
        index
        for index, clause in enumerate(clauses)
        if UNAVAILABLE.search(clause) or clause.startswith(REFUSAL_PREFIXES)
    ]
    if not limitations:
        return "답변"

    first_limit = limitations[0]
    table_start = next(
        (
            index
            for index, clause in enumerate(clauses)
            if TABLE_SEPARATOR.fullmatch(clause)
        ),
        len(clauses),
    )
    # 보류 이전의 답변, 명시적인 부분 확인, 별도 항목의 본문을 부분 답변 신호로 봅니다.
    # 보류 뒤에 붙는 일반 설명만으로는 일부 질문에 답했다고 간주하지 않습니다.
    if (
        first_limit > 0
        or PARTIAL_SCOPE.search(text)
        or any(
            (
                ANSWER_BLOCK.match(clause)
                or (index > table_start and clause.startswith("|"))
            )
            and index not in limitations
            for index, clause in enumerate(clauses)
        )
    ):
        return "부분 답변"
    return "거절"


def is_refusal(response: str) -> bool:
    """질문의 답을 보류한 응답을 판별합니다."""
    return classify_abstention(response) == "거절"


def get_expected_behavior(item: dict) -> str | None:
    """문항의 기대 행동('답변' 또는 '거절')을 읽습니다. 정보가 없으면 None입니다.

    기존 평가셋은 expected_behavior, 검수본은 llm_answerability를 씁니다.
    """
    behavior = str(item.get("expected_behavior") or "").strip()
    if behavior:
        if behavior not in ("답변", "거절"):
            raise ValueError(
                f"{item['question_id']}: 알 수 없는 expected_behavior입니다: {behavior}"
            )
        return behavior

    answerability = str(item.get("llm_answerability") or "").strip()
    if not answerability:
        return None
    if answerability not in BEHAVIOR_BY_ANSWERABILITY:
        raise ValueError(
            f"{item['question_id']}: 알 수 없는 llm_answerability입니다: {answerability}"
        )
    return BEHAVIOR_BY_ANSWERABILITY[answerability]


def summarize_abstention(scores: list[dict]) -> dict:
    """답변 가능·불가 문항을 나눠 거절 성능을 집계합니다.

    - answerable_accuracy: 답변해야 하는 문항 중 답변한 비율
    - abstention_recall: 거절해야 하는 문항 중 거절한 비율
    - balanced_accuracy: 두 비율의 평균 (한쪽 문항이 없으면 None)
    문항 수가 적으면 비율이 크게 흔들리므로 맞힌 수와 문항 수를 함께 반환합니다.
    """
    judged = [
        score
        for score in scores
        if score.get("expected_behavior")
        and score.get("actual_behavior") in ("답변", "부분 답변", "거절")
    ]

    def rate(expected: str) -> tuple[int, int, float | None]:
        group = [score for score in judged if score["expected_behavior"] == expected]
        correct = sum(
            (score["actual_behavior"] == "거절") == (expected == "거절")
            for score in group
        )
        return correct, len(group), correct / len(group) if group else None

    answered, answerable_total, answerable_accuracy = rate("답변")
    refused, unanswerable_total, abstention_recall = rate("거절")
    if answerable_accuracy is None or abstention_recall is None:
        balanced_accuracy = None
    else:
        balanced_accuracy = (answerable_accuracy + abstention_recall) / 2

    return {
        "answerable_accuracy": answerable_accuracy,
        "answerable_correct": answered,
        "answerable_total": answerable_total,
        "abstention_recall": abstention_recall,
        "abstention_correct": refused,
        "abstention_total": unanswerable_total,
        "balanced_accuracy": balanced_accuracy,
    }


def _subset_name(value: Any) -> str | None:
    """subset 값을 묶음 이름으로 읽습니다. 비어 있거나 글자가 아니면 None입니다."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def group_by_subset(rows: list[dict]) -> dict[str, list[dict]]:
    """문항을 subset별로 묶고 마지막에 전체를 붙입니다.

    subset이 있는 문항이 하나도 없으면 전체만 반환합니다.
    일부 문항만 subset이 비어 있으면 '미지정'으로 묶습니다.
    """
    groups: dict[str, list[dict]] = {}
    if any(_subset_name(row.get(SUBSET_FIELD)) for row in rows):
        for row in rows:
            name = _subset_name(row.get(SUBSET_FIELD)) or UNASSIGNED_SUBSET
            groups.setdefault(name, []).append(row)
    groups[ALL_SUBSETS] = list(rows)
    return groups


def score_result(item: dict, result: dict, *, strip_markup: bool = False) -> dict:
    """한 문항의 문서 검색, 근거 검색, 핵심 값 포함 여부와 답변·거절 행동을 확인합니다."""
    if result["status"] == "skipped":
        return {
            "question_id": item["question_id"],
            "status": "skipped",
        }
    if result["status"] != "completed":
        return {
            "question_id": item["question_id"],
            "status": result["status"],
            "actual_behavior": "실행 실패",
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

    # 검색만 한 결과는 답변이 없으므로 답변 지표(핵심 값·답변/거절)를 매기지 않습니다.
    # 0점이 아니라 None으로 두어 평균과 거절 집계에서 빠지게 합니다.
    retrieval_only = result.get("mode") == RETRIEVAL_ONLY_MODE
    if retrieval_only:
        key_field_scores = {
            "key_field_match": None,
            "key_field_recall": None,
            "key_field_review": [],
        }
    else:
        key_field_scores = score_key_fields(
            item["key_fields"],
            result.get("response"),
            question_type=item.get("question_type"),
            reference=item.get("answer"),
            question=item.get("question"),
        )

    # 답변 불가 문항, 근거가 없는 문항, 검색 청크를 저장하지 않은 결과는 채점하지 않습니다.
    quotes = parse_evidence_quotes(item, strip_markup)
    contexts = result.get("contexts")
    if item.get("llm_answerability") != "답변 불가" and quotes and contexts:
        evidence_scores = score_evidence(quotes, contexts, strip_markup)
    else:
        evidence_scores = {
            "evidence_recall": None,
            "evidence_hit": None,
            "evidence_mrr": None,
        }

    verification = {
        "verification_status": None,
        "verify_ok": None,
        "verification_detail": None,
    }
    response = result.get("response")
    settings = result.get("settings") or {}
    generation = settings.get("generation") or {}
    context_format = generation.get("context_format", "v1")
    if (
        not retrieval_only
        and isinstance(response, str)
        and response.strip()
        and isinstance(contexts, list)
        and contexts
        and all(isinstance(context, str) and context.strip() for context in contexts)
        and context_format in {"v1", "doc_block"}
    ):
        detail = check_answer({"answer": response}, contexts, context_format)
        verification = {
            "verification_status": "검증 통과" if detail["verify_ok"] else "검증 실패",
            "verify_ok": detail["verify_ok"],
            "verification_detail": detail,
        }

    return {
        "question_id": item["question_id"],
        "status": "completed",
        "source_recall": source_recall,
        **verification,
        **key_field_scores,
        "expected_behavior": get_expected_behavior(item),
        "actual_behavior": None
        if retrieval_only
        else classify_abstention(result.get("response"), result["status"]),
        **evidence_scores,
    }


def get_strip_markup(config: dict) -> bool:
    """근거 채점에서 표·제목 기호를 뺄지 읽습니다. 기본값은 false입니다."""
    value = config.get("evaluation", {}).get("strip_markup", False)
    if not isinstance(value, bool):
        raise ValueError("evaluation.strip_markup은 true 또는 false여야 합니다.")  # noqa: TRY004
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description="평가 결과를 채점합니다.")
    parser.add_argument("result_path", type=Path, help="채점할 JSONL 결과 파일")
    parser.add_argument(
        "--config", type=Path, help="평가 실행에 쓴 설정 파일 (기본 evaluation.yaml)"
    )
    args = parser.parse_args()
    result_path = args.result_path
    # 평가 실행과 같은 평가셋·채점 기준을 쓰도록 설정 파일에서 읽습니다.
    config = (
        load_evaluation_config(args.config) if args.config else load_evaluation_config()
    )
    dataset_path = config["evaluation"]["dataset_path"]
    strip_markup = get_strip_markup(config)

    # run.py와 같은 방식으로 검수본 형식(case_id, turn_id)을 실행용 문항으로 바꿉니다.
    dataset = prepare_evaluation_rows(load_dataset(dataset_path))
    results = load_dataset(result_path)
    items_by_id = {item["question_id"]: item for item in dataset}

    scores = []
    for result in results:
        item = items_by_id[result["question_id"]]
        score = score_result(item, result, strip_markup=strip_markup)
        if _subset_name(item.get(SUBSET_FIELD)):
            score[SUBSET_FIELD] = item[SUBSET_FIELD]
        scores.append(score)
        print(score)

    groups = group_by_subset(scores)
    if len(groups) == 1:
        print("거절 평가:", summarize_abstention(scores))
        return
    for name, group in groups.items():
        print(f"거절 평가 ({name}, {len(group)}문항):", summarize_abstention(group))


if __name__ == "__main__":
    main()
