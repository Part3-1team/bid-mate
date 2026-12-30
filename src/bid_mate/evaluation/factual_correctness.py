"""RAGAS 사실 정확도 점수와 문항별 채점 근거를 기록합니다."""

from math import isfinite
from typing import Any

from ragas.metrics.collections import FactualCorrectness

from bid_mate.generation.citations import strip_citations


class TracedFactualCorrectness(FactualCorrectness):
    """RAGAS의 기존 계산을 사용하면서 양방향 중간 결과를 수집합니다."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.directions: dict[str, dict[str, Any]] = {}
        self._active_trace: dict[str, Any] = {}

    async def _decompose_and_verify_claims(self, text_to_decompose, reference_text):
        # RAGAS 0.4.4의 F1 호출 순서는 응답→모범 답안, 모범 답안→응답입니다.
        direction = (
            "response_to_reference" if not self.directions else "reference_to_response"
        )
        self._active_trace = {"claims": None, "verdicts": None, "reason": None}
        self.directions[direction] = self._active_trace
        return await super()._decompose_and_verify_claims(
            text_to_decompose, reference_text
        )

    async def _decompose_claims(self, text: str) -> list[str]:
        try:
            claims = await super()._decompose_claims(text)
        except Exception as error:
            self._active_trace["reason"] = (
                f"claim_decomposition_error:{type(error).__name__}"
            )
            raise
        self._active_trace["claims"] = claims
        if not claims:
            self._active_trace["reason"] = "empty_claims"
        elif any(not claim.strip() for claim in claims):
            self._active_trace["reason"] = "blank_claim"
        return claims

    async def _verify_claims(self, claims: list[str], reference: str):
        try:
            result = await super()._verify_claims(claims, reference)
        except Exception as error:
            self._active_trace["reason"] = (
                f"fact_verification_error:{type(error).__name__}"
            )
            raise
        self._active_trace["verdicts"] = [
            entry.model_dump() for entry in result.statements
        ]
        if not result.statements:
            self._active_trace["reason"] = "empty_verdicts"
        elif len(result.statements) != len(claims):
            self._active_trace["reason"] = "incomplete_verdicts"
        elif any(entry.verdict not in (0, 1) for entry in result.statements):
            self._active_trace["reason"] = "invalid_verdict"
        return result


async def evaluate_factual_correctness(
    item: Any, judge: Any, *, enabled: bool = True
) -> dict[str, Any]:
    """문항별 점수, 채점 상태, 사유 및 주장·판정 기록을 반환합니다."""
    question_id = item["question_id"]
    record = {
        "question_id": question_id,
        "score": None,
        "status": "excluded",
        "reason": None,
        "directions": {},
        "review_reason": (
            "historical_zero_despite_matching_answer"
            if question_id in ("Q022", "LLM-Q022-1")
            else None
        ),
    }
    if not enabled:
        return {**record, "reason": "evaluation_disabled"}
    if item["expected_behavior"] == "거절":
        return {**record, "reason": "expected_abstention"}

    for field in ("response", "reference"):
        value = item.get(field)
        if not isinstance(value, str) or not value.strip():
            return {**record, "status": "failed", "reason": f"missing_{field}"}

    response = strip_citations(item["response"]).strip()
    if not response:
        return {**record, "status": "failed", "reason": "missing_response"}

    metric = TracedFactualCorrectness(llm=judge, mode="f1")
    try:
        result = await metric.ascore(response=response, reference=item["reference"])
    # API, 구조화 응답 파싱, 점수 계산 오류를 문항 단위로 기록합니다.
    except Exception as error:  # noqa: BLE001
        status_reason = f"scoring_error:{type(error).__name__}"
        result = None
    else:
        status_reason = (
            None
            if isfinite(result.value) and 0 <= result.value <= 1
            else "invalid_score"
        )

    record["directions"] = metric.directions
    for direction, trace in metric.directions.items():
        if trace["reason"]:
            status_reason = f"{direction}:{trace['reason']}"
            break
    if status_reason is None and len(metric.directions) != 2:
        status_reason = "missing_direction"
    if status_reason:
        return {**record, "status": "failed", "reason": status_reason}
    return {**record, "status": "success", "score": result.value}
