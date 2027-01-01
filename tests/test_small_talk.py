import pytest

from bid_mate.generation.small_talk import small_talk_reply


@pytest.mark.parametrize(
    "question", ["안녕하세요", "안녕!", "고마워~", "네, 감사합니다."]
)
def test_small_talk_gets_fixed_reply(question):
    assert small_talk_reply(question)


@pytest.mark.parametrize(
    "question",
    [
        "안녕하세요, A 사업의 예산은?",
        "고마워. 그럼 사업기간은?",
        "방금 답변을 요약해줘",
        "",
    ],
)
def test_real_question_is_not_small_talk(question):
    assert small_talk_reply(question) is None
