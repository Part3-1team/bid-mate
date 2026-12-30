"""BM25 검색기 테스트. 실제 형태소 분석기를 쓰고 외부 API는 호출하지 않습니다."""

import subprocess
import sys

import pytest
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding

from bid_mate.config import ROOT, load_config
from bid_mate.retrieval import bm25, search

TEXTS = {
    "a-0": "<table><tr><td>사업예산</td><td>1,234,000,000원</td></tr></table>",
    "a-1": "제안서는 마감일까지 전자조달시스템으로 제출해야 합니다.",
    "b-0": "사업 기간은 계약일로부터 120일입니다.",
    "b-1": "GIS 통계 기반 재난 안전 데이터를 분석합니다.",
    "c-0": "입찰 참가 자격은 소프트웨어 사업자입니다.",
}


@pytest.fixture
def store():
    documents = [
        Document(
            page_content=text,
            metadata={"chunk_id": chunk_id, "document_id": f"{chunk_id[0]}.hwp"},
        )
        for chunk_id, text in TEXTS.items()
    ]
    return FAISS.from_documents(documents, DeterministicFakeEmbedding(size=8))


def _ids(found):
    return [document.metadata["chunk_id"] for document, _ in found]


def test_tokenize_ignores_particles_tags_and_case():
    first, second, table = bm25.tokenize_texts(
        ["제안서를 제출", "제안서의 제출은", "<tr><td>GIS 통계</td></tr>"]
    )

    assert first == second == ["제안서", "제출"]
    assert table == ["gis", "통계"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("제안서의 제출은 어떻게 하나요?", "a-1"),
        ("gis 통계", "b-1"),
        ("1,234,000,000", "a-0"),
        ("소프트웨어 사업자만 참가할 수 있나요?", "c-0"),
    ],
)
def test_search_finds_matching_words(store, query, expected):
    found = bm25.get_bm25_index(store).search(query, 3)

    assert _ids(found)[0] == expected
    scores = [score for _, score in found]
    assert scores == sorted(scores, reverse=True)
    assert min(scores) > 0


@pytest.mark.parametrize("query", ["우주선 발사", "?!", "td tr table"])
def test_search_returns_nothing_without_common_words(store, query):
    assert bm25.get_bm25_index(store).search(query, 3) == []


def test_index_without_words_returns_nothing():
    index = bm25.Bm25Index([Document(page_content="---")])

    assert index.search("예산", 3) == []


def test_index_is_built_once_per_store(store):
    assert bm25.get_bm25_index(store) is bm25.get_bm25_index(store)


def test_bm25_mode_keeps_original_text_and_metadata(store):
    config = {"retrieval": {"top_k": 2, "mode": "bm25"}}

    hit = search.retrieve_documents("사업예산 1,234,000,000원", store, config)["hits"][
        0
    ]

    assert hit["rank"] == 1
    assert (hit["chunk_id"], hit["document_id"]) == ("a-0", "a.hwp")
    assert hit["text"] == TEXTS["a-0"]


def test_hybrid_mode_includes_bm25_best_match(store):
    config = {"retrieval": {"top_k": 3, "fetch_k": 5, "mode": "hybrid"}}

    hits = search.retrieve_documents("GIS 통계", store, config)["hits"]

    assert len(hits) == len({hit["chunk_id"] for hit in hits}) == 3
    # BM25에서는 이 청크만 나오므로 두 순위를 합치면 1위입니다.
    assert hits[0]["chunk_id"] == "b-1"


def test_r2_config_is_valid():
    config = load_config(ROOT / "configs/experiments/ret_r1_hybrid.yaml")

    options = search.get_retrieval_options(config)

    assert (options.mode, options.top_k, options.fetch_k) == ("hybrid", 5, 20)


@pytest.mark.parametrize(
    ("name", "mode", "dense_weight"),
    [
        ("ret_r1_bm25", "bm25", 0.5),
        ("ret_r1_hybrid_w03", "hybrid", 0.3),
        ("ret_r1_hybrid_w07", "hybrid", 0.7),
    ],
)
def test_r1_extra_configs_change_only_search(name, mode, dense_weight):
    config = load_config(ROOT / f"configs/experiments/{name}.yaml")
    base = load_config(ROOT / "configs/experiments/ret_r0_baseline.yaml")

    options = search.get_retrieval_options(config)

    assert (options.mode, options.dense_weight) == (mode, dense_weight)
    assert (options.top_k, options.fetch_k) == (5, 20)
    assert all(config[key] == base[key] for key in ("data", "chunking", "embedding"))


def test_dense_search_does_not_load_korean_analyzer():
    code = (
        "import sys, bid_mate.retrieval.search; "
        "sys.exit('kiwipiepy' in sys.modules or 'rank_bm25' in sys.modules)"
    )

    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
