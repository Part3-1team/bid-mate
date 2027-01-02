"""검색이 필요 없는 짧은 인사말에 정해진 문구로 답합니다."""

import re

GREETING = re.compile(r"안녕(하세요|하십니까)?|반가워요?|반갑습니다|하이|hi|hello")
THANKS = re.compile(
    r"(네|넵|정말|너무)?(고마워요?|고맙습니다|감사해요?|감사합니다|땡큐|thanks|thankyou)"
)


DEFAULT_REPLY = "네, 더 궁금한 점이 있으면 질문해 주세요."


def small_talk_reply(question: str) -> str | None:
    """질문 전체가 인사말이면 답할 문구를, 아니면 None을 반환합니다."""
    text = re.sub(r"[\W_]+", "", question).lower()
    if GREETING.fullmatch(text):
        return "안녕하세요! 궁금한 사업명과 함께 질문해 주세요."
    if THANKS.fullmatch(text):
        return "도움이 되었다니 다행입니다. 더 궁금한 점이 있으면 질문해 주세요."
    return None
