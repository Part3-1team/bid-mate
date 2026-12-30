"""검색 설정(fetch_k·diversity·mode) 테스트. 외부 API 없이 작은 FAISS 인덱스로 확인합니다."""

import pytest
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from bid_mate.retrieval import search

VOCAB = ("예산", "기간", "자격", "장소")


class KeywordEmbeddings(Embeddings):
    """단어 출현 횟수를 벡터로 씁니다. 순위를 테스트에서 예측할 수 있게 합니다."""

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text):
        # 길이 1로 맞춰 L2 거리 순서가 코사인 유사도 순서와 같게 합니다.
        vector = [float(text.count(word)) + 0.01 for word in VOCAB]
        norm = sum(value * value for value in vector) ** 0.5
        return [value / norm for value in vector]


def _doc(chunk_id, document_id, text):
    return Document(
        page_content=text,
        metadata={
            "chunk_id": chunk_id,
            "document_id": document_id,
            "source": document_id,
        },
    )


# '예산' 질문의 유사도 순서: a-0 > a-2 > a-1 > b-0 > a-3 > c-0 > b-1.
# A 문서에 '예산' 청크가 몰려 있어 기본 검색 상위 3개가 모두 A 문서입니다.
DOCS = [
    _doc("a-0", "a.hwp", "예산 예산 예산"),
    _doc("a-1", "a.hwp", "예산 예산 기간"),
    _doc("a-2", "a.hwp", "예산 예산 예산 장소"),
    _doc("a-3", "a.hwp", "예산 기간"),
    _doc("b-0", "b.pdf", "예산 예산 자격 기간"),
    _doc("b-1", "b.pdf", "장소 장소"),
    _doc("c-0", "c.hwp", "기간 자격 장소"),
]


@pytest.fixture
def store():
    return FAISS.from_documents(DOCS, KeywordEmbeddings())


def _config(**retrieval):
    return {"retrieval": {"top_k": 3, **retrieval}}


def _ids(result):
    return [hit["chunk_id"] for hit in result["hits"]]


# ---------- 기본값 (기존 동작 유지) ----------


def test_default_matches_previous_similarity_search(store):
    result = search.retrieve_documents("예산", store, _config())

    expected = store.similarity_search_with_score("예산", k=3)
    assert _ids(result) == [doc.metadata["chunk_id"] for doc, _ in expected]
    assert [hit["score"] for hit in result["hits"]] == [
        -float(distance) for _, distance in expected
    ]
    first = result["hits"][0]
    assert first["rank"] == 1
    assert set(first) == {
        "rank",
        "chunk_id",
        "document_id",
        "text",
        "score",
        "metadata",
    }


def test_fetch_k_alone_does_not_change_default_result(store):
    assert _ids(search.retrieve_documents("예산", store, _config(fetch_k=7))) == _ids(
        search.retrieve_documents("예산", store, _config())
    )


def test_empty_query_returns_no_hits(store):
    assert search.retrieve_documents("  ", store, _config()) == {
        "query": "",
        "hits": [],
    }


# ---------- 설정 검증 ----------


@pytest.mark.parametrize(
    ("retrieval", "message"),
    [
        ({"fetch_k": 2}, "fetch_k는 top_k 이상"),
        ({"fetch_k": True}, "fetch_k는 1 이상"),
        ({"diversity": "rerank"}, "diversity는"),
        ({"mode": "sparse"}, "mode는"),
        ({"mmr_lambda": 1.5}, "mmr_lambda는"),
        ({"max_chunks_per_doc": 0}, "max_chunks_per_doc는"),
        ({"mode": "hybrid", "diversity": "mmr"}, "함께 바꿀 수 없습니다"),
    ],
)
def test_invalid_options_are_rejected(retrieval, message):
    with pytest.raises(ValueError, match=message):
        search.get_retrieval_options(_config(**retrieval))


@pytest.mark.parametrize("mode", ["bm25", "hybrid"])
def test_bm25_modes_wait_for_dependency_approval(mode):
    with pytest.raises(NotImplementedError, match="승인"):
        search.get_retrieval_options(_config(mode=mode))


def test_defaults_are_filled():
    options = search.get_retrieval_options(_config())

    assert options.fetch_k == 3
    assert options.mode == "dense"
    assert options.diversity == "none"


# ---------- R3 다양성·문서별 검색 ----------


def test_default_concentrates_on_one_document(store):
    """비교 기준: 기본 검색은 상위 3개가 모두 A 문서입니다."""
    result = search.retrieve_documents("예산", store, _config())

    assert {hit["document_id"] for hit in result["hits"]} == {"a.hwp"}


def test_per_doc_limit_caps_chunks_per_document(store):
    result = search.retrieve_documents(
        "예산",
        store,
        _config(diversity="per_doc_limit", fetch_k=7, max_chunks_per_doc=2),
    )

    documents = [hit["document_id"] for hit in result["hits"]]
    assert len(documents) == 3
    assert documents.count("a.hwp") == 2
    assert "b.pdf" in documents
    assert [hit["rank"] for hit in result["hits"]] == [1, 2, 3]


def test_per_doc_search_collects_best_chunks_of_each_document(store):
    result = search.retrieve_documents(
        "예산",
        store,
        _config(
            diversity="per_doc_search", fetch_k=7, max_docs=3, max_chunks_per_doc=1
        ),
    )

    assert _ids(result) == ["a-0", "b-0", "c-0"]
    scores = [hit["score"] for hit in result["hits"]]
    assert scores == sorted(scores, reverse=True)


def test_per_doc_search_has_no_duplicate_chunks(store):
    result = search.retrieve_documents(
        "예산",
        store,
        _config(top_k=5, diversity="per_doc_search", fetch_k=7, max_chunks_per_doc=3),
    )

    assert len(_ids(result)) == len(set(_ids(result))) <= 5


def test_mmr_returns_top_k_distinct_chunks(store):
    result = search.retrieve_documents(
        "예산", store, _config(diversity="mmr", fetch_k=7, mmr_lambda=0.3)
    )

    assert len(set(_ids(result))) == 3
    assert result["hits"][0]["chunk_id"] == "a-0"


def test_search_in_document_stays_inside_document(store):
    found = search.search_in_document("예산", store, "c.hwp", k=5)

    assert [doc.metadata["chunk_id"] for doc, _ in found] == ["c-0"]


def test_limit_per_document_with_fewer_candidates_than_top_k():
    candidates = [(DOCS[0], 0.9), (DOCS[1], 0.8)]

    assert search.limit_per_document(candidates, top_k=5, max_per_document=1) == [
        (DOCS[0], 0.9)
    ]


# ---------- R1 순위 합치기 (BM25 검색기는 승인 후) ----------


def test_reciprocal_rank_fusion_rewards_agreement():
    dense = [(DOCS[0], -0.1), (DOCS[1], -0.2), (DOCS[2], -0.3)]
    bm25 = [(DOCS[1], 9.0), (DOCS[4], 5.0)]

    fused = search.reciprocal_rank_fusion([dense, bm25], [0.5, 0.5], k=60)

    assert [doc.metadata["chunk_id"] for doc, _ in fused] == [
        "a-1",
        "a-0",
        "b-0",
        "a-2",
    ]
    assert fused[0][1] == pytest.approx(0.5 / 62 + 0.5 / 61)


def test_reciprocal_rank_fusion_respects_weights():
    dense = [(DOCS[0], -0.1)]
    bm25 = [(DOCS[4], 9.0)]

    fused = search.reciprocal_rank_fusion([dense, bm25], [0.2, 0.8])

    assert fused[0][0].metadata["chunk_id"] == "b-0"


def test_reciprocal_rank_fusion_checks_weight_count():
    with pytest.raises(ValueError, match="가중치"):
        search.reciprocal_rank_fusion([[]], [0.5, 0.5])


def test_hybrid_path_fuses_dense_and_bm25_when_available(store, monkeypatch):
    """BM25 검색기를 넣으면 이 경로가 그대로 쓰입니다."""
    monkeypatch.setattr(search, "BM25_AVAILABLE", True)
    monkeypatch.setattr(
        search, "_bm25_search", lambda query, store, k: [(DOCS[6], 3.0), (DOCS[4], 2.0)]
    )

    hybrid = search.retrieve_documents(
        "예산", store, _config(mode="hybrid", fetch_k=7, dense_weight=0.3)
    )
    bm25_only = search.retrieve_documents("예산", store, _config(mode="bm25"))

    assert "c-0" in _ids(hybrid)
    assert _ids(bm25_only) == ["c-0", "b-0"]
