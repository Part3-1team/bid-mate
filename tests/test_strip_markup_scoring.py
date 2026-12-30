"""근거 채점에서 표·제목 기호를 빼는 설정(strip_markup)을 확인합니다. API를 호출하지 않습니다."""

import json

import pytest

from bid_mate.evaluation import score as score_module
from bid_mate.evaluation.results import evaluate_records
from bid_mate.evaluation.score import (
    get_strip_markup,
    normalize_for_match,
    score_evidence,
    score_result,
)

# 정답 근거는 표가 줄글로 풀린 이전 파싱에서 뽑았습니다.
QUOTE = "사업기간 계약일로부터 6개월"
# 새 파싱은 같은 내용을 Markdown 표, HTML 표, 제목 기호로 담습니다.
MARKDOWN_TABLE = "| 구분 | 내용 |\n| --- | --- |\n| 사업기간 | 계약일로부터 6개월 |"
HTML_TABLE = (
    '<table><tr><td colspan="2">사업기간</td><td>계약일로부터<br>6개월</td></tr>'
)
HEADING = "## **사업기간** 계약일로부터 6개월"


def _item():
    return {
        "question_id": "LLM-Q000-1",
        "source_files": '["first.pdf"]',
        "key_fields": "",
        "llm_answerability": "답변 가능",
        "reviewed_evidence": json.dumps([{"quote": QUOTE}], ensure_ascii=False),
    }


def _result(contexts):
    return {
        "question_id": "LLM-Q000-1",
        "status": "completed",
        "sources": ["first.pdf, PDF 뷰어 1쪽"],
        "response": "답변입니다.",
        "contexts": contexts,
    }


def test_normalize_keeps_markup_by_default_and_strips_when_asked():
    assert normalize_for_match("| 사업기간 |") == "|사업기간|"
    assert normalize_for_match("| 사업기간 |", strip_markup=True) == "사업기간"
    assert normalize_for_match("<td>**가**</td> # 나", strip_markup=True) == "가나"


@pytest.mark.parametrize("context", [MARKDOWN_TABLE, HTML_TABLE, HEADING])
def test_markup_context_is_found_only_with_strip(context):
    quotes = [normalize_for_match(QUOTE)]

    assert score_evidence(quotes, [context])["evidence_hit"] is False
    assert score_evidence(quotes, [context], strip_markup=True) == {
        "evidence_recall": 1.0,
        "evidence_hit": True,
        "evidence_mrr": 1.0,
    }


def test_score_result_default_is_unchanged_and_option_strips():
    result = _result(["보안 요구사항", MARKDOWN_TABLE])

    assert score_result(_item(), result)["evidence_recall"] == 0.0
    stripped = score_result(_item(), result, strip_markup=True)
    assert stripped["evidence_recall"] == 1.0
    assert stripped["evidence_mrr"] == 0.5


def test_evaluate_records_passes_strip_option():
    item = {**_item(), "question": "사업 기간은?", "answer": "6개월"}
    result = {**_result([HTML_TABLE]), "question": "사업 기간은?"}

    assert evaluate_records([item], [result])[0]["evidence_recall"] == 0.0
    row = evaluate_records([item], [result], strip_markup=True)[0]
    assert row["evidence_recall"] == 1.0


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({}, False),
        ({"evaluation": {}}, False),
        ({"evaluation": {"strip_markup": True}}, True),
    ],
)
def test_get_strip_markup_reads_config(config, expected):
    assert get_strip_markup(config) is expected


def test_get_strip_markup_rejects_non_bool():
    with pytest.raises(ValueError, match="strip_markup"):
        get_strip_markup({"evaluation": {"strip_markup": "true"}})


def test_score_main_reads_strip_option_from_config_file(tmp_path, monkeypatch, capsys):
    dataset_path = tmp_path / "review.jsonl"
    row = {
        "case_id": "LLM-Q000",
        "turn_id": "1",
        "question": "사업 기간은?",
        "reviewed_answer": "6개월",
        "source_files": '["first.pdf"]',
        "key_fields": "",
        "llm_answerability": "답변 가능",
        "reviewed_evidence": json.dumps([{"quote": QUOTE}], ensure_ascii=False),
    }
    dataset_path.write_text(
        json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    result_path = tmp_path / "result.jsonl"
    result_path.write_text(
        json.dumps(_result([MARKDOWN_TABLE]), ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    config_path = tmp_path / "v2.yaml"
    loaded = []

    def fake_load(path=None):
        loaded.append(path)
        return {"evaluation": {"dataset_path": dataset_path, "strip_markup": True}}

    monkeypatch.setattr(score_module, "load_evaluation_config", fake_load)
    monkeypatch.setattr(
        "sys.argv", ["score", str(result_path), "--config", str(config_path)]
    )

    score_module.main()

    assert loaded == [config_path]
    assert "'evidence_recall': 1.0" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("quote", "context"),
    [
        ("<별지 1> 서식 제출", "&lt;별지 1&gt; 서식 제출"),
        ("<별지 1> 서식 제출", "<td><별지 1></td><td>서식 제출</td>"),
        ("응답시간 < 3초", "| 응답시간 | &lt; 3초 |"),
        ("R&D 사업", "<td>R&amp;D 사업</td>"),
    ],
)
def test_strip_matches_escaped_characters(quote, context):
    quotes = [normalize_for_match(quote, strip_markup=True)]

    assert score_evidence(quotes, [context], strip_markup=True)["evidence_hit"] is True


def test_strip_keeps_text_between_unpaired_brackets():
    # 부등호 뒤의 본문을 태그로 보고 지우면 안 됩니다.
    text = "응답시간 < 3초 이내<td>가용성 > 99%</td>"

    assert normalize_for_match(text, strip_markup=True) == "응답시간3초이내가용성99%"
