"""질문에서 문서를 찾아 범위를 좁히는 검색(R3·R4) 테스트. 외부 API를 쓰지 않습니다."""

import pytest
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding

from bid_mate.config import ROOT, load_config
from bid_mate.retrieval import search
from bid_mate.retrieval.document_match import DocumentMatcher, parse_document_name

LIBRARY = "가상시_2024년 도서관 좌석예약시스템 구축 용역.hwp"
PARKING = "가상시_[재공고] 공영주차장 요금정산시스템 고도화.hwp"
CLINIC = "재단법인 나래의료원_진료기록 보관시스템 기능개선 사업(긴급).pdf"
SHARED_A = "다온연구원_통합정보시스템 고도화 용역.hwp"
SHARED_B = "라온진흥원_통합정보시스템 고도화 용역.hwp"
OFFICE = "가상시교육청_급식 식단관리시스템 개발.hwp"
NAMES = [LIBRARY, PARKING, CLINIC, SHARED_A, SHARED_B, OFFICE]


@pytest.fixture(scope="module")
def matcher():
    return DocumentMatcher(NAMES)


def test_parse_name_removes_notice_year_and_legal_form():
    assert parse_document_name(PARKING).title == "공영주차장요금정산시스템고도화"
    name = parse_document_name(CLINIC)
    assert name.organization == "나래의료원"
    assert name.title == "진료기록보관시스템기능개선사업"


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("도서관 좌석 예약 시스템 구축 용역의 예산은?", [LIBRARY]),
        ("나래의료원 진료기록 보관 사업의 기간은?", [CLINIC]),
        ("나래의료원 사업의 참가 자격은?", [CLINIC]),
        (f"「{PARKING}」 문서의 하자보수 기간은?", [PARKING]),
        # 짧은 기관명(가상시)이 들어 있어도 긴 기관명(가상시교육청)만 봅니다.
        ("가상시교육청이 발주한 사업은?", [OFFICE]),
        (
            "도서관 좌석예약시스템 구축 용역과 진료기록 보관시스템 기능개선 사업 비교",
            [LIBRARY, CLINIC],
        ),
        # 사업명이 같으면 기관명으로 가리고, 기관명도 없으면 고르지 않습니다.
        ("라온진흥원 통합정보시스템 고도화 용역의 예산은?", [SHARED_B]),
        ("통합정보시스템 고도화 용역의 예산은?", []),
        ("시스템 구축 용역의 예산은 보통 얼마인가요?", []),
        ("입찰 참가 자격을 알려줘", []),
    ],
)
def test_find_documents_named_in_question(matcher, question, expected):
    assert sorted(matcher.find(question)) == sorted(expected)


@pytest.fixture(scope="module")
def store():
    documents = [
        Document(
            page_content=f"{topic} 예산 조건 {number}",
            metadata={"chunk_id": f"{name}-{number}", "document_id": name},
        )
        for name, topic in zip(
            NAMES, ("도서관", "주차", "진료", "연구", "진흥", "급식"), strict=True
        )
        for number in range(4)
    ]
    return FAISS.from_documents(documents, DeterministicFakeEmbedding(size=8))


def _documents(store, question, **retrieval):
    config = {"retrieval": {"top_k": 5, "fetch_k": 5, **retrieval}}
    hits = search.retrieve_documents(question, store, config)["hits"]
    assert len({hit["chunk_id"] for hit in hits}) == len(hits)
    return [hit["document_id"] for hit in hits]


ONE = "도서관 좌석예약시스템 구축 용역의 예산은?"
TWO = "도서관 좌석예약시스템 구축 용역과 진료기록 보관시스템 기능개선 사업의 예산 비교"


@pytest.mark.parametrize("mode", ["dense", "bm25", "hybrid"])
def test_single_searches_only_in_matched_document(store, mode):
    # 문서에 청크가 4개뿐이면 다른 문서로 채우지 않습니다.
    assert _documents(store, ONE, mode=mode, document_match="single") == [LIBRARY] * 4


@pytest.mark.parametrize("mode", ["dense", "bm25", "hybrid"])
def test_multi_alternates_between_matched_documents(store, mode):
    found = _documents(store, TWO, mode=mode, document_match="multi")

    assert len(found) == 5
    assert set(found[:2]) == set(found[2:4]) == {LIBRARY, CLINIC}


@pytest.mark.parametrize(
    ("question", "options"),
    [
        (ONE, {"document_match": "multi"}),
        (TWO, {"document_match": "single"}),
        (TWO, {"document_match": "all", "max_docs": 1}),
        ("입찰 참가 자격을 알려줘", {"document_match": "all"}),
    ],
)
def test_other_questions_search_all_documents(store, question, options):
    assert _documents(store, question, **options) == _documents(store, question)


@pytest.mark.parametrize(
    ("question", "document_ids", "expected"),
    [
        (f"「{PARKING}」 문서에서 하자보수 기간은?", [PARKING], "하자보수 기간은?"),
        ("나래의료원의 「진료기록 보관시스템」 예산 금액은?", [CLINIC], "예산 금액은?"),
        ("도서관 좌석예약시스템 구축 용역의 예산 금액은?", [LIBRARY], "예산 금액은?"),
        # 내용을 묻는 말은 사업명에 있는 단어라도 남깁니다.
        (
            "「도서관 좌석예약시스템 구축」에서 좌석예약시스템 점검 주기는?",
            [LIBRARY],
            "좌석예약시스템 점검 주기는?",
        ),
        (
            "「도서관 좌석예약시스템 구축」과 「진료기록 보관시스템 기능개선」의 기간 비교",
            [LIBRARY, CLINIC],
            "기간 비교",
        ),
        # 다른 따옴표와 고르지 않은 문서의 이름은 그대로 둡니다.
        ("나래의료원 ‘제출 서류’ 목록은?", [CLINIC], "‘제출 서류’ 목록은?"),
        ("나래의료원 사업의 참가 자격은?", [LIBRARY], "나래의료원 사업의 참가 자격은?"),
        # 이름만 적은 질문은 빼면 남는 말이 없어 그대로 씁니다.
        (
            "도서관 좌석예약시스템 구축 용역",
            [LIBRARY],
            "도서관 좌석예약시스템 구축 용역",
        ),
    ],
)
def test_drop_names_keeps_what_is_asked(matcher, question, document_ids, expected):
    assert matcher.drop_names(question, document_ids) == expected


def test_document_name_changes_only_matched_search(store, monkeypatch):
    queries = []
    embed = store._embed_query
    monkeypatch.setattr(
        store, "_embed_query", lambda text: queries.append(text) or embed(text)
    )
    question = f"「{LIBRARY}」 문서에서 예산 조건은?"
    options = {"document_match": "all", "document_name": "drop"}

    assert set(_documents(store, question, **options)) == {LIBRARY}
    _documents(store, question, document_match="all")
    _documents(store, "입찰 참가 자격을 알려줘", **options)

    assert queries == ["예산 조건은?", question, "입찰 참가 자격을 알려줘"]

    # both는 두 질문으로 찾아 합칩니다. 뺄 이름이 없으면 한 번만 검색합니다.
    queries.clear()
    assert set(_documents(store, question, document_match="all", document_name="both"))
    assert queries == [question, "예산 조건은?"]


def test_both_names_takes_top_chunks_of_each_search(store, monkeypatch):
    question = f"「{LIBRARY}」 문서에서 예산 조건은?"
    found = {
        question: ["a", "b", "c"],
        "예산 조건은?": ["d", "b", "e"],
    }
    monkeypatch.setattr(
        search,
        "_search_in_documents",
        lambda query, *args: [
            (Document(page_content=name, metadata={"chunk_id": name}), 0.0)
            for name in found[query]
        ],
    )
    options = search.get_retrieval_options(
        {"retrieval": {"top_k": 3, "document_match": "all", "document_name": "both"}}
    )
    chunks = [d.page_content for d, _ in search._search(question, store, options)]
    assert chunks[0] == "b"  # 두 검색에 모두 나온 청크가 먼저입니다.
    assert set(chunks) == {"a", "b", "d"}


def test_all_uses_both(store):
    assert set(_documents(store, ONE, document_match="all")) == {LIBRARY}
    assert set(_documents(store, TWO, document_match="all")) == {LIBRARY, CLINIC}


@pytest.mark.parametrize(
    ("name", "expected"),
    [("ret_r4_document_filter", "single"), ("ret_r3_matched_documents", "all")],
)
def test_experiment_configs(name, expected):
    config = load_config(ROOT / f"configs/experiments/{name}.yaml")
    base = load_config(ROOT / "configs/experiments/ret_r0_baseline.yaml")

    assert search.get_retrieval_options(config).document_match == expected
    assert all(config[key] == base[key] for key in ("data", "chunking", "embedding"))


@pytest.mark.parametrize(
    "retrieval",
    [
        {"document_match": "yes"},
        {"document_match": "single", "diversity": "per_doc_search"},
        {"document_match": "all", "document_name": "yes"},
        {"document_name": "both"},
    ],
)
def test_invalid_options(retrieval):
    with pytest.raises(ValueError, match="document_match|document_name"):
        search.get_retrieval_options({"retrieval": {"top_k": 5, **retrieval}})


SHORT_NAMES = [
    "가상대학교_차세대 포털·학사 정보시스템 구축사업.pdf",
    "나래과학기술원_학사시스템 기능개선 사업.hwp",
    "다온특별시_2024년 지도정보 플랫폼 및 연계 시스템 고도화 용역.hwp",
    "라온연금공단_이러닝시스템 운영 용역.hwp",
    "라온연금공단_보험료 지원 정보시스템 보완.hwp",
    "마루시_버스정보시스템 구축사업.hwp",
    "바다시_버스정보시스템 구축사업.hwp",
    "한빛수산회_수산물 직매장 재구축 용역.hwp",
    "새솔의료원_진료기록 통합보관시스템 개발.hwp",
    "누리재단_연구비 관리시스템 고도화.hwp",
]
PORTAL, CAMPUS, MAP, LEARNING, *_, CLINIC_SHORT, _ = SHORT_NAMES


@pytest.fixture(scope="module")
def short_matcher():
    return DocumentMatcher(SHORT_NAMES)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("가상대 차세대 포털 사업의 예산은?", [PORTAL]),
        ("나래과기원 학사시스템 개선 사업의 참가 자격은?", [CAMPUS]),
        ("다온시 지도 플랫폼 사업에서 연계 대상은?", [MAP]),
        ("라온연금 이러닝 사업의 기간은?", [LEARNING]),
        # 가운데 말(통합)을 뺀 이름도 찾습니다.
        ("새솔 진료기록 보관시스템 사업의 기간은?", [CLINIC_SHORT]),
        ("가상대 포털 사업과 라온연금 이러닝 사업의 기간 비교", [PORTAL, LEARNING]),
        # 이름만으로 한 문서를 가릴 수 없거나 이름이 없으면 고르지 않습니다.
        ("버스정보시스템 구축 사업의 예산은?", []),
        ("시스템 구축 사업의 예산은?", []),
        ("입찰 참가 자격을 알려줘", []),
        # 내용에 다른 사업의 단어가 나와도 이어서 적은 사업이 아니면 더 고르지 않습니다.
        ("가상대 포털 사업의 진료기록 보관시스템 연계 조건은?", [PORTAL]),
    ],
)
def test_short_names_find_one_clear_document(short_matcher, question, expected):
    assert short_matcher.find(question) == []
    assert sorted(short_matcher.find_with_short_names(question)) == sorted(expected)


@pytest.mark.parametrize("question", [ONE, TWO, "나래의료원 사업의 참가 자격은?"])
def test_short_names_keep_documents_already_found(matcher, question):
    found = matcher.find_with_short_names(question)

    assert list(found) == matcher.find(question)
    assert matcher.drop_short_names(question, found) == matcher.drop_names(
        question, list(found)
    )


def test_drop_short_names_keeps_what_is_asked(short_matcher):
    question = "가상대 차세대 포털 사업의 하자보수 기간은?"
    found = short_matcher.find_with_short_names(question)
    assert short_matcher.drop_short_names(question, found) == "하자보수 기간은?"

    question = "가상대 차세대 포털 사업"
    found = short_matcher.find_with_short_names(question)
    assert short_matcher.drop_short_names(question, found) == question


def test_short_names_option_is_off_by_default(store):
    question = "도서관 좌석예약 사업의 예산은?"
    options = {"document_match": "all", "document_name": "both"}

    assert _documents(store, question, **options) == _documents(store, question)
    assert set(_documents(store, question, **options, short_names=True)) == {LIBRARY}


@pytest.mark.parametrize(
    "retrieval",
    [{"short_names": True}, {"document_match": "all", "short_names": "yes"}],
)
def test_short_names_rejects_invalid_options(retrieval):
    with pytest.raises((TypeError, ValueError), match="short_names"):
        search.get_retrieval_options({"retrieval": {"top_k": 5, **retrieval}})


def test_r8_config_changes_only_short_names():
    configs = ROOT / "configs" / "experiments"
    base = load_config(configs / "ret_r7_both_names.yaml")["retrieval"]
    r8 = load_config(configs / "ret_r8_short_names.yaml")["retrieval"]
    final = load_config(configs / "final_g0.yaml")["retrieval"]

    assert r8 == {**base, "short_names": True}
    assert final["short_names"] is True
