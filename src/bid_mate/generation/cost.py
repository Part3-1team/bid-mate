"""토큰 사용량으로 질문당 생성 비용을 추정합니다."""

from typing import Any

# 100만 토큰당 (입력, 출력) 달러. OpenAI 모델 페이지 기준입니다.
PRICES = {
    "gpt-6-luna": (0.10, 0.50),
}


def estimate_cost(usage: dict[str, Any], generation: dict[str, Any]) -> float | None:
    """생성 비용(달러)을 추정합니다. 가격이나 토큰 수를 모르면 None입니다.

    캐시 할인·할증은 반영하지 않으므로 실제 청구액과 조금 다를 수 있습니다.
    """
    price = PRICES.get(generation.get("model"))
    if price is None or not {"input_tokens", "output_tokens"} <= usage.keys():
        return None
    price_in, price_out = price
    cost = usage["input_tokens"] * price_in + usage["output_tokens"] * price_out
    return round(cost / 1_000_000, 8)
