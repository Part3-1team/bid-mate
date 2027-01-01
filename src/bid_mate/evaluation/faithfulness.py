"""RAGAS 근거 충실도와 문항별 주장 진단을 기록합니다."""

import re
from collections import Counter
from collections.abc import Mapping
from math import isfinite
from typing import Any

from ragas.metrics.collections import Faithfulness
from ragas.metrics.collections.faithfulness.util import NLIStatementOutput

from bid_mate.evaluation.score import classify_abstention
from bid_mate.generation.citations import strip_citations

WITHHOLDING_ACTION = (
    r"(?:확인|답변|판단|파악|특정)할 수 없(?:습니다|다|음)"
    r"|찾을 수 없(?:습니다|다|음)|확인 불가"
)
SCOPED_LIMIT = re.compile(
    r"(?:(?:따라서|다만)\s+)?(?:검색 결과가 없어\s+|문서에서\s+)?"
    rf"(?:{WITHHOLDING_ACTION})"
    r"|(?:제공된|검색된)\s+(?:문서|자료|발췌문|문맥|검색 결과)"
    r"(?:\s*(?:내용|발췌))?(?:에서(?:는)?|에는?|만으로는?|를\s*근거로(?:는)?)"
    r"\s+[^,;]*(?:"
    rf"{WITHHOLDING_ACTION}|(?:기재|명시|제시|포함|확인)되(?:어 있)?지 않(?:습니다|다|음)"
    r"|(?:관련|해당)\s*정보가 없(?:습니다|다|음))"
)
MIXED_CLAUSE = re.compile(
    r"지만|으나|반면|있으므로|(?:되|하|있|했)으며|이고\s|이며\s"
    r"|라고\s+(?:명시|기재|설명)"
)


def _is_withholding_only(text: str) -> bool:
    """제공된 근거의 한계만 말하는 문장인지 보수적으로 확인합니다."""
    text = re.sub(r"【[^】]*】|(?m:^\s*\**출처\**\s*[:：].*$)", "", text)
    phrases = re.split(r"(?<=[.!?。])\s+|\n+", text.replace("*", ""))
    clauses = [phrase.strip(" .!?。") for phrase in phrases if phrase.strip(" .!?。")]
    return bool(clauses) and all(
        SCOPED_LIMIT.fullmatch(clause) and not MIXED_CLAUSE.search(clause)
        for clause in clauses
    )


class TracedFaithfulness(Faithfulness):
    """기존 RAGAS 주장 분해와 NLI 계산 과정에서 진단 정보를 수집합니다."""

    def __init__(self, judge: Any, *, has_withholding: bool) -> None:
        super().__init__(llm=judge)
        self.has_withholding = has_withholding
        self.claims: list[str] = []
        self.excluded_claims: list[str] = []
        self.verdicts: list[dict[str, Any]] = []
        self.reason: str | None = None
        self.stage = "statement_generation"

    async def _create_statements(self, question: str, response: str) -> list[str]:
        self.claims = await super()._create_statements(question, response)
        if not self.claims:
            self.reason = "empty_claims"
            return []
        if any(not statement.strip() for statement in self.claims):
            self.reason = "blank_claim"
            return []
        if not self.has_withholding:
            return self.claims

        factual_claims = []
        for statement in self.claims:
            if _is_withholding_only(statement):
                self.excluded_claims.append(statement)
            else:
                factual_claims.append(statement)
        if not factual_claims:
            self.reason = "pure_abstention"
        return factual_claims

    async def _create_verdicts(
        self, statements: list[str], context: str
    ) -> NLIStatementOutput:
        self.stage = "fact_verification"
        result = await super()._create_verdicts(statements, context)
        self.verdicts = [entry.model_dump() for entry in result.statements]
        if not result.statements:
            self.reason = "empty_verdicts"
        elif any(entry.verdict not in (0, 1) for entry in result.statements):
            self.reason = "invalid_verdict"
        elif any(not entry.reason.strip() for entry in result.statements):
            self.reason = "missing_verdict_reason"
        elif Counter(
            " ".join(entry.statement.split()) for entry in result.statements
        ) != Counter(" ".join(statement.split()) for statement in statements):
            self.reason = "unmatched_verdicts"
        return result


async def evaluate_faithfulness(
    item: Mapping[str, Any], judge: Any, *, enabled: bool = True
) -> dict[str, Any]:
    """정상 점수, 평가 제외, 평가 실패를 문항별 사유와 함께 반환합니다."""
    response = item.get("response")
    behavior = classify_abstention(response, item.get("status"))
    record = {
        "question_id": item["question_id"],
        "behavior": behavior,
        "score": None,
        "status": "excluded",
        "reason": None,
        "claims": [],
        "excluded_claims": [],
        "verdicts": [],
        "context_sources": [],
    }
    if not enabled:
        return {**record, "reason": "evaluation_disabled"}
    if behavior == "실행 제외":
        return {**record, "reason": "generation_skipped"}
    if behavior in ("실행 실패", "빈 응답"):
        reason = "generation_failed" if behavior == "실행 실패" else "missing_response"
        return {**record, "status": "failed", "reason": reason}

    has_withholding = behavior in ("거절", "부분 답변")
    if has_withholding and _is_withholding_only(response):
        return {**record, "reason": "pure_abstention"}
    contexts = item.get("contexts")
    if contexts is None or (isinstance(contexts, (list, tuple)) and not contexts):
        return {**record, "reason": "missing_contexts"}
    if not isinstance(contexts, (list, tuple)) or any(
        not isinstance(context, str) or not context.strip() for context in contexts
    ):
        return {**record, "status": "failed", "reason": "invalid_contexts"}
    question = item.get("question")
    if not isinstance(question, str) or not question.strip():
        return {**record, "status": "failed", "reason": "missing_question"}

    sources = item.get("source_labels")
    if isinstance(sources, (list, tuple)) and len(sources) == len(contexts):
        record["context_sources"] = list(sources)

    scoring_response = strip_citations(response).strip()
    if not scoring_response:
        return {**record, "status": "failed", "reason": "missing_response"}

    metric = TracedFaithfulness(judge, has_withholding=has_withholding)
    try:
        result = await metric.ascore(
            user_input=question,
            response=scoring_response,
            retrieved_contexts=list(contexts),
        )
    except Exception as error:  # noqa: BLE001 - 외부 응답 및 파싱 예외를 문항 단위로 기록합니다.
        record.update(
            status="failed", reason=f"{metric.stage}_error:{type(error).__name__}"
        )
    else:
        if metric.reason == "pure_abstention":
            record["reason"] = metric.reason
        elif metric.reason or not isfinite(result.value) or not 0 <= result.value <= 1:
            record.update(status="failed", reason=metric.reason or "invalid_score")
        else:
            record.update(status="success", score=result.value)

    record.update(
        claims=metric.claims,
        excluded_claims=metric.excluded_claims,
        verdicts=metric.verdicts,
    )
    return record
