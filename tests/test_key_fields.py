"""핵심값 검증에서 재현한 사례와 보수적인 문맥 판정을 테스트합니다."""

import pytest

from bid_mate.evaluation.key_fields import score_key_fields


@pytest.mark.parametrize(
    ("fields", "response", "expected"),
    [
        ("수량=5곳", "다섯 곳", True),
        ("수량=5곳", "15곳", False),
        ("금액=11,270,000,000원", "112억 7천만 원", True),
        ("기준=10% 이상", "10% 이하", False),
        ("기간=24개월 이내", "2년 이내", True),
        ("기술=90%;가격=10%", "기술 10%, 가격 90%", False),
        ("수량=5곳|5개|다섯 곳", "다섯 곳", True),
        ("수량=5곳|다섯 곳;지역=서울", "다섯 곳", False),
        ("종료일=2025-11-14", "2025년 11월 14일", True),
        ("수량=5곳", "**5**곳", True),
        ("수량=5곳", "**5곳**", True),
        ("금액=1,000원", "1,000 원", True),
        ("수량=5곳", "5\n곳", True),
        ("수량=5곳", "5\t곳", True),
        ("비율=10%", "１０％", True),
        ("수량=5곳", "5\u00a0곳", True),
        ("지역=서울", "서울", True),
        ("기준=10% 이상", "최소 10%", True),
        ("기준=10% 이하", "최대 10%", True),
        ("비율=10%", "110%", False),
        ("세금=VAT 포함", "VAT 제외", False),
        ("세금=VAT 포함", "VAT 포함이 아닙니다", False),
        ("A_금액=100만원;B_금액=200만원", "A는 200만원, B는 100만원", False),
        ("A_금액=100만원;B_금액=100만원", "A는 100만원", False),
        ("A_금액=100만원;B_금액=200만원", "A는 100만원, B는 200만원", True),
    ],
)
def test_key_field_regressions(fields, response, expected):
    assert score_key_fields(fields, response)["key_field_match"] is expected


@pytest.mark.parametrize(
    ("fields", "response", "expected", "review"),
    [
        ("수량=15개", "1 5개", False, []),
        ("수량=15개", "1,5개", False, []),
        ("수량=5개", "5.5개", False, []),
        ("수량=5개", "-5개", False, []),
        ("수량=5개", "−5개", False, []),
        ("비율=10%", "10% p", False, []),
        ("기간=5개월", "5달러입니다.", False, []),
        ("수량=5개", "5개가 아닙니다.", False, []),
        ("수량=5개", "5개가 맞지 않습니다.", False, []),
        ("수량=5개", "5개라고 했지만 6개입니다.", None, ["수량"]),
        ("기준=10% 이상", "10% 초과", False, []),
        ("기준=10% 이하", "10%를 넘지 않습니다.", True, []),
        ("기준=10% 이상", "10% 미만은 불가합니다.", True, []),
        ("세금=VAT 제외", "부가세를 포함하지 않습니다.", True, []),
        ("부가세=VAT 포함", "부가가치세(VAT) 포함 금액입니다.", True, []),
        ("부가세=VAT 제외", "VAT 미포함 금액입니다.", True, []),
        ("조건=배송비 제외", "배송비를 포함하지 않습니다.", True, []),
        ("조건=배송비 포함", "배송비가 포함되지 않습니다.", False, []),
        ("방식=방문 제출", "방문 제출은 허용되지 않습니다.", False, []),
        ("지역=서울|서울시", "서울시가 아닙니다.", False, []),
        ("지역=서울", "서울 또는 대전입니다.", None, ["지역"]),
        ("기간=30일", "1개월", False, []),
        ("기간=30일|1개월", "1개월", True, []),
        ("종료일=2025-02", "2025.02.14", False, []),
        ("종료일=2025-11-14", "종료일은 2025. 11. 14.입니다.", True, []),
        ("금액=-150,000,000원", "-1억 5천만 원", True, []),
        ("종료일=2025-02-30", "2025년 2월 30일", False, []),
        ("비율=10%", "답변 불가. 【10%】", False, []),
        ("수량=5개", "약 5개입니다.", None, ["수량"]),
        ("수량=5개", "5~10개입니다.", None, ["수량"]),
        ("기술=90%;가격=10%", "비율은 90%, 10%입니다.", None, ["기술", "가격"]),
        (
            "금액1=100만원;금액2=200만원",
            "각 금액은 100만원 및 200만원입니다.",
            None,
            ["금액1", "금액2"],
        ),
        (
            "A_금액=100만원;B_금액=200만원",
            "| 사업 | 금액 |\n|---|---|\n| A | 100만원 |\n| B | 200만원 |",
            True,
            [],
        ),
        (
            "A_금액=100만원;B_금액=200만원",
            "| 항목 | A | B |\n|---|---|---|\n| 금액 | 200만원 | 100만원 |",
            False,
            [],
        ),
    ],
)
def test_key_field_boundaries_and_review(fields, response, expected, review):
    result = score_key_fields(fields, response)
    assert result["key_field_match"] is expected
    assert result["key_field_review"] == review
    if review:
        assert result["key_field_recall"] is None


def test_comparison_requires_subject_even_when_value_types_differ():
    fields = "A=100만원;B=24개월"
    unbound = score_key_fields(fields, "100만원, 24개월", question_type="비교·종합형")
    bound = score_key_fields(
        fields, "A는 100만원, B는 2년", question_type="비교·종합형"
    )

    assert unbound["key_field_match"] is None
    assert unbound["key_field_review"] == ["A", "B"]
    assert bound["key_field_match"] is True


@pytest.mark.parametrize(
    (
        "fields",
        "response",
        "reference",
        "question",
        "question_type",
        "expected",
        "review",
    ),
    [
        pytest.param(
            "금액=112억 7천만원;2024=30%;2025=40%;2026=30%;부가세=VAT 포함",
            "사업예산은 11,270,000,000원이며, VAT 포함 금액입니다. "
            "분할 지급률은 2024학년도 약 30%, 2025학년도 약 40%, 2026학년도 약 30%입니다.",
            "사업예산은 112억 7천만원입니다. 2024학년도 약 30%, 2025학년도 약 40%, "
            "2026학년도 약 30%이며 VAT 포함입니다.",
            "",
            "사실 추출형",
            True,
            [],
            id="Q000-1-budget-and-reference-approximation",
        ),
        pytest.param(
            "금액=157,300,000원;부가세=VAT 포함",
            "사업비는 157,300,000원이며, 금액 단위는 원이고 부가세 포함으로 명시됩니다.",
            "",
            "",
            "사실 추출형",
            True,
            [],
            id="Q006-1-project-cost-alias",
        ),
        pytest.param(
            "기산점=착수일;종료=2025-11-14",
            "과업기간은 착수일부터 2025년 11월 14일까지입니다. "
            "즉, 착수일을 기산점으로 하며 2025년 11월 14일에 종료됩니다.",
            "",
            "",
            "사실 추출형",
            True,
            [],
            id="Q009-1-start-and-end",
        ),
        pytest.param(
            "기산점=계약체결일;종료=2025-02",
            "사업기간은 계약체결일부터 2025년 2월까지입니다.",
            "",
            "",
            "사실 추출형",
            True,
            [],
            id="Q016-1-month-endpoint",
        ),
        pytest.param(
            "증명=정보시스템 개발 서비스|8111159901",
            "- 직접생산확인증명서: 전산업무개발용 직접생산확인증명서가 필요합니다. "
            "세부품명은 정보시스템개발서비스, 세부품명번호는 8111159901입니다.",
            "",
            "",
            "조건 확인형",
            True,
            [],
            id="Q023-1-certificate-continuation",
        ),
        pytest.param(
            "금액1=100만원;금액2=200만원;부가세=VAT 포함",
            "- D01 「시스템 구축 사업」: 사업예산은 100만원이며 VAT 포함입니다.\n"
            "- D03 「운영 개선 사업」: 자료가 없어 사업비를 확인할 수 없습니다.",
            "- 예시기관 시스템 구축사업: 100만원, 부가세 포함.\n"
            "- 운영 개선 사업: 200만원, 부가세 포함.",
            "D01 「시스템 구축 사업」과 D03 「운영 개선 사업」의 사업비를 알려주세요.",
            "조건 검색형",
            None,
            ["금액2"],
            id="Q032-1-indexed-document-without-evidence",
        ),
        pytest.param(
            "철도중간=20부;철도최종=50부;저장매체=10세트;수협최종=10부",
            "| 구분 | 수협중앙회 ISMP | 국가철도공단 ISP |\n"
            "| --- | --- | --- |\n"
            "| 제출물 | 제공된 발췌문에서 확인할 수 없음 | "
            "착수보고서·중간보고서는 각 20부, 최종보고서는 제본 50부 및 저장매체 10세트 |",
            "",
            "",
            "비교·종합형",
            None,
            ["수협최종"],
            id="Q039-1-table-subject-and-deliverable",
        ),
    ],
)
def test_missed_and_ambiguous_baseline_cases(
    fields, response, reference, question, question_type, expected, review
):
    result = score_key_fields(
        fields,
        response,
        reference=reference,
        question=question,
        question_type=question_type,
        include_details=True,
    )

    assert result["key_field_match"] is expected
    assert result["key_field_review"] == review
    assert all(
        entry["status"] == ("review" if entry["field"] in review else "correct")
        for entry in result["key_field_details"]
    )


def test_approximation_is_limited_to_same_reference_field_and_value():
    reference = "2024학년도 약 30%, 2025학년도 30%입니다."
    result = score_key_fields(
        "2024=30%;2025=30%", "2024학년도 약 30%, 2025학년도 약 30%", reference=reference
    )
    assert result["key_field_match"] is None
    assert result["key_field_review"] == ["2025"]
    assert (
        score_key_fields("비율=30%", "약 35%", reference="약 30%")["key_field_match"]
        is None
    )


def test_certificate_does_not_claim_nonadjacent_product():
    result = score_key_fields(
        "증명=정보시스템 개발 서비스",
        "직접생산확인증명서: 해당 증명서가 필요합니다. 별도로 인원 조건도 있습니다. "
        "세부품명은 정보시스템 개발 서비스입니다.",
    )
    assert result["key_field_match"] is False


def test_date_endpoint_does_not_accept_negated_or_earlier_date():
    for response in (
        "2025년 11월 14일에 종료되지 않습니다.",
        "종료일은 2025-11-14 이전입니다.",
    ):
        assert score_key_fields("종료=2025-11-14", response)["key_field_match"] is False


def test_composite_report_field_does_not_borrow_other_business_or_report_amount():
    result = score_key_fields(
        "철도중간=20부;철도최종=50부;수협최종=10부",
        "| 구분 | 수협 | 철도공단 |\n| --- | --- | --- |\n"
        "| 제출물 | 최종보고서 50부 | 중간보고서 10부, 최종보고서 20부 |",
        question_type="비교·종합형",
        include_details=True,
    )
    assert result["key_field_match"] is False
    assert [detail["status"] for detail in result["key_field_details"]] == [
        "incorrect"
    ] * 3


def test_indexed_document_distinguishes_unconfirmed_value_from_wrong_value():
    fields = "금액1=100만원;금액2=200만원"
    reference = "- 첫 시스템 구축사업: 100만원.\n- 둘째 운영 개선사업: 200만원."
    question = "D01 「첫 시스템 구축사업」과 D02 「둘째 운영 개선사업」의 금액은?"
    for second, expected in [
        ("D02는 200만원인지 확인할 수 없습니다.", "review"),
        ("D02의 사업비는 300만원이며, VAT 여부는 확인할 수 없습니다.", "incorrect"),
    ]:
        result = score_key_fields(
            fields,
            f"D01의 사업예산은 100만원입니다. {second}",
            reference=reference,
            question=question,
            include_details=True,
        )
        assert [detail["status"] for detail in result["key_field_details"]] == [
            "correct",
            expected,
        ]


def test_parallel_shared_prohibition_and_opposite_condition():
    fields = (
        "공동수급=공동수급과 하도급은 모두 불허|공동수급 불허;"
        "하도급=공동수급과 하도급은 모두 불허|하도급 불허"
    )
    assert (
        score_key_fields(fields, "공동수급과 하도급은 모두 불허됩니다.")[
            "key_field_match"
        ]
        is True
    )
    assert (
        score_key_fields(fields, "공동수급과 하도급은 모두 허용됩니다.")[
            "key_field_match"
        ]
        is False
    )
    assert (
        score_key_fields(fields, "공동수급은 불허, 하도급은 허용됩니다.")[
            "key_field_match"
        ]
        is False
    )


def test_phase_scopes_for_table_prose_and_swapped_periods():
    fields = (
        "전체기간=총 6개월;1차기간=계약일부터 4개월;"
        "2차기간=1차 사업 완료일부터 2개월;1차시스템=시스템 구축;"
        "1차데이터=초기 데이터 구축;2차SW=리포팅툴 사용 S/W;"
        "2차출력양식=리포트 출력양식 개발"
    )
    prose = (
        "사업기간은 총 6개월이며, 1차 사업은 계약일부터 4개월, "
        "2차 사업은 1차 사업 완료일부터 2개월입니다. "
        "1차 사업은 시스템 구축 및 초기 데이터 구축을 수행합니다. "
        "2차 사업은 리포팅툴 사용 S/W 및 리포트 출력양식 개발을 수행합니다."
    )
    table = (
        "사업기간은 총 6개월입니다.\n\n| 구분 | 기간 | 사업 내용 |\n|---|---|---|\n"
        "| 1차 사업 | 계약일부터 4개월 | 시스템 구축 및 초기 데이터 구축 |\n"
        "| 2차 사업 | 1차 사업 완료일부터 2개월 | 리포팅툴 사용 S/W 및 리포트 출력양식 개발 |"
    )
    for response in (prose, table):
        assert (
            score_key_fields(fields, response, question_type="비교")["key_field_match"]
            is True
        )
        swapped = (
            response.replace("계약일부터 4개월", "TEMP")
            .replace("1차 사업 완료일부터 2개월", "계약일부터 4개월")
            .replace("TEMP", "1차 사업 완료일부터 2개월")
        )
        result = score_key_fields(
            fields, swapped, question_type="비교", include_details=True
        )
        assert result["key_field_match"] is False
        details = {d["field"]: d["status"] for d in result["key_field_details"]}
        assert details["1차기간"] == details["2차기간"] == "incorrect"


@pytest.mark.parametrize(
    "response",
    [
        "공동수급은 모두 불허되는 것은 아닙니다.",
        "공동수급은 불허되지 않습니다.",
        "공동수급을 불허하는 것은 아닙니다.",
    ],
)
def test_negative_prohibition_does_not_match_prohibition(response):
    score = score_key_fields("공동수급=불허", response)
    assert score["key_field_match"] is False


def test_plain_prohibition_still_matches():
    assert (
        score_key_fields("공동수급=불허", "공동수급은 불허합니다.")["key_field_match"]
        is True
    )
