"""인덱스에서 질문과 가까운 청크를 찾습니다.

`retrieval` 설정은 모두 생략할 수 있고, 생략하면 기존과 같은 FAISS 유사도 검색
상위 `top_k`개를 반환합니다.

- `top_k`: 생성 단계에 넘기는 청크 수
- `fetch_k`: 다시 고르기 전에 가져올 후보 수 (기본 `top_k`). `diversity`에서 씁니다
- `mode`: `dense`(기본, 벡터 유사도) / `bm25`(단어 일치) / `hybrid`(두 방식의 후보
  `fetch_k`개씩을 순위로 합침)
- `diversity`: `none`(기본) / `mmr` / `per_doc_limit` / `per_doc_search`
  - `mmr`: 후보 `fetch_k`개에서 서로 덜 비슷한 청크를 고릅니다 (`mmr_lambda`, 기본 0.5)
  - `per_doc_limit`: 후보 `fetch_k`개에서 문서당 `max_chunks_per_doc`개(기본 2)까지만 남깁니다
  - `per_doc_search`: 후보에 나온 문서 `max_docs`개(기본 3)마다 그 문서 안에서 따로 검색해
    문서당 `max_chunks_per_doc`개씩 모은 뒤 점수 순으로 `top_k`개를 고릅니다
- `document_match`: 질문에 나온 사업명·기관명으로 문서를 찾아 범위를 좁힙니다
  (`document_match.py`). `mode`와 함께 쓸 수 있고, 문서를 못 찾거나 `max_docs`개보다 많이
  찾으면 전체에서 검색합니다
  - `none`(기본) / `single`(R4): 문서를 1개 찾았을 때만 그 문서 안에서 검색합니다
  - `multi`(R3): 2개 이상 찾았을 때만 문서마다 따로 검색해 번갈아 담습니다
  - `all`: `single`과 `multi`를 모두 씁니다
- `document_name`: `document_match`로 문서를 찾은 뒤 질문 속 기관명·사업명을 다루는 방법 (R7).
  문서를 못 찾으면 질문을 그대로 씁니다
  - `keep`(기본): 그대로 둡니다 / `drop`: 빼고 검색합니다
  - `both`: 그대로 둔 질문과 뺀 질문으로 각각 검색해 순위로 합칩니다(RRF, `rrf_k`).
    금액·기간은 사업명이 적힌 개요 청크에, 자격·세부 조건은 다른 청크에 있기 때문입니다
- `short_names`(R8): `true`면 `document_match`가 '고려대 포털 사업'처럼 줄여 쓴 이름도 찾습니다.
  기본은 `false`이고, 기존 방법으로 찾은 문서는 바뀌지 않습니다
- `rrf_k`(기본 60), `dense_weight`(기본 0.5): `hybrid`에서 순위를 합칠 때 씁니다
- `query_rewrite`: 후속 질문의 검색 질문을 만드는 방법. `concat`(기본, 앞 질문을 이어 붙임) /
  `llm`(완전한 질문으로 다시 씀, `rewrite.py`). 검색 전에 `pipeline.py`에서 씁니다
- `query_route`: `none`(기본, 항상 검색) / `llm`(검색이 필요 없는 질문은 검색하지 않음,
  `route.py`). 질문에 답할 때만 쓰고 검색 단독 평가에는 쓰지 않습니다
"""

import math
from dataclasses import dataclass
from itertools import zip_longest
from typing import Any

from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document

from bid_mate.retrieval.bm25 import get_bm25_index
from bid_mate.retrieval.document_match import get_document_matcher

MODES = ("dense", "bm25", "hybrid")
DIVERSITY_MODES = ("none", "mmr", "per_doc_limit", "per_doc_search")
QUERY_REWRITES = ("concat", "llm")
QUERY_ROUTES = ("none", "llm")
DOCUMENT_MATCHES = ("none", "single", "multi", "all")
DOCUMENT_NAMES = ("keep", "drop", "both")

ScoredDocument = tuple[Document, float]


@dataclass(frozen=True)
class RetrievalOptions:
    """검증한 검색 설정입니다. 값이 없으면 기존 동작과 같은 기본값을 씁니다."""

    top_k: int
    fetch_k: int
    mode: str = "dense"
    diversity: str = "none"
    mmr_lambda: float = 0.5
    max_chunks_per_doc: int = 2
    max_docs: int = 3
    rrf_k: int = 60
    dense_weight: float = 0.5
    query_rewrite: str = "concat"
    query_route: str = "none"
    document_match: str = "none"
    document_name: str = "keep"
    short_names: bool = False


def get_retrieval_options(config: dict[str, Any]) -> RetrievalOptions:
    """`retrieval` 설정을 읽고 검증합니다. 잘못된 값은 원인을 알리는 오류로 멈춥니다."""
    retrieval = config["retrieval"]
    top_k = _positive_int(retrieval, "top_k", None)
    fetch_k = _positive_int(retrieval, "fetch_k", top_k)
    if fetch_k < top_k:
        raise ValueError("retrieval.fetch_k는 top_k 이상이어야 합니다.")
    mode = _choice(retrieval, "mode", MODES, "dense")
    diversity = _choice(retrieval, "diversity", DIVERSITY_MODES, "none")
    if mode != "dense" and diversity != "none":
        # 한 번에 하나만 바꿔 비교하기 위해 두 설정을 함께 쓰지 않습니다.
        raise ValueError(
            "retrieval.mode와 retrieval.diversity는 함께 바꿀 수 없습니다."
        )
    document_match = _choice(retrieval, "document_match", DOCUMENT_MATCHES, "none")
    if document_match != "none" and diversity != "none":
        raise ValueError(
            "retrieval.document_match와 retrieval.diversity는 함께 쓸 수 없습니다."
        )
    document_name = _choice(retrieval, "document_name", DOCUMENT_NAMES, "keep")
    if document_name != "keep" and document_match == "none":
        raise ValueError("retrieval.document_name은 document_match와 함께 써야 합니다.")
    short_names = retrieval.get("short_names", False)
    if not isinstance(short_names, bool):
        raise TypeError("retrieval.short_names는 true 또는 false여야 합니다.")
    if short_names and document_match == "none":
        raise ValueError("retrieval.short_names는 document_match와 함께 써야 합니다.")
    return RetrievalOptions(
        top_k=top_k,
        fetch_k=fetch_k,
        mode=mode,
        diversity=diversity,
        mmr_lambda=_unit_float(retrieval, "mmr_lambda", 0.5),
        max_chunks_per_doc=_positive_int(retrieval, "max_chunks_per_doc", 2),
        max_docs=_positive_int(retrieval, "max_docs", 3),
        rrf_k=_positive_int(retrieval, "rrf_k", 60),
        dense_weight=_unit_float(retrieval, "dense_weight", 0.5),
        query_rewrite=_choice(retrieval, "query_rewrite", QUERY_REWRITES, "concat"),
        query_route=_choice(retrieval, "query_route", QUERY_ROUTES, "none"),
        document_match=document_match,
        document_name=document_name,
        short_names=short_names,
    )


def _positive_int(section: dict[str, Any], name: str, default: int | None) -> int:
    value = section.get(name, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"retrieval.{name}는 1 이상의 정수여야 합니다.")
    return value


def _unit_float(section: dict[str, Any], name: str, default: float) -> float:
    value = section.get(name, default)
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not 0 <= value <= 1
    ):
        raise ValueError(f"retrieval.{name}는 0 이상 1 이하 숫자여야 합니다.")
    return float(value)


def _choice(
    section: dict[str, Any], name: str, choices: tuple[str, ...], default: str
) -> str:
    value = section.get(name, default)
    if value not in choices:
        raise ValueError(f"retrieval.{name}는 {', '.join(choices)} 중 하나여야 합니다.")
    return value


def retrieve_documents(
    query: str, store: FAISS, config: dict[str, Any]
) -> dict[str, Any]:
    """검색 결과를 query와 hits 형식으로 반환합니다."""
    query = query.strip()
    if not query:
        return {"query": query, "hits": []}

    options = get_retrieval_options(config)
    found = _search(query, store, options)
    hits = [
        {
            "rank": rank,
            "chunk_id": document.metadata["chunk_id"],
            "document_id": document.metadata["document_id"],
            "text": document.page_content,
            "score": score,
            "metadata": dict(document.metadata),
        }
        for rank, (document, score) in enumerate(found, 1)
    ]
    return {"query": query, "hits": hits}


def _search(
    query: str, store: FAISS, options: RetrievalOptions
) -> list[ScoredDocument]:
    """설정에 맞는 방식으로 찾고, 클수록 관련 있는 점수와 함께 반환합니다."""
    document_ids = _match_documents(query, store, options)
    if document_ids:
        queries = _document_queries(query, store, document_ids, options)
        found = [
            _search_in_documents(text, store, document_ids, options) for text in queries
        ]
        if len(found) == 1:
            return found[0]
        return reciprocal_rank_fusion(found, [1.0, 1.0], options.rrf_k)[: options.top_k]
    if options.mode != "dense":
        return _search_with_bm25(query, store, options)
    if options.diversity == "none":
        # 기본값은 기존 코드와 같은 호출입니다. FAISS 값은 거리이므로 부호를 바꿉니다.
        found = store.similarity_search_with_score(query, k=options.top_k)
        return [(document, -float(distance)) for document, distance in found]

    embedding = store._embed_query(query)
    if options.diversity == "mmr":
        found = store.max_marginal_relevance_search_with_score_by_vector(
            embedding,
            k=options.top_k,
            fetch_k=options.fetch_k,
            lambda_mult=options.mmr_lambda,
        )
        return [(document, -float(distance)) for document, distance in found]

    candidates = _dense_by_vector(store, embedding, options.fetch_k)
    if options.diversity == "per_doc_limit":
        return limit_per_document(candidates, options.top_k, options.max_chunks_per_doc)

    document_ids = list(
        dict.fromkeys(document.metadata["document_id"] for document, _ in candidates)
    )[: options.max_docs]
    merged = [
        found
        for document_id in document_ids
        for found in _search_in_document_by_vector(
            store, embedding, document_id, options.max_chunks_per_doc
        )
    ]
    merged.sort(key=lambda pair: pair[1], reverse=True)
    return _dedupe(merged)[: options.top_k]


def _match_documents(query: str, store: FAISS, options: RetrievalOptions) -> list[str]:
    """범위를 좁힐 문서 ID입니다. 빈 목록이면 전체에서 검색합니다."""
    if options.document_match == "none":
        return []
    matcher = get_document_matcher(store)
    if options.short_names:
        document_ids = list(matcher.find_with_short_names(query))
    else:
        document_ids = matcher.find(query)
    if len(document_ids) == 1:
        return document_ids if options.document_match in ("single", "all") else []
    if len(document_ids) > options.max_docs:
        return []
    return document_ids if options.document_match in ("multi", "all") else []


def _document_queries(
    query: str, store: FAISS, document_ids: list[str], options: RetrievalOptions
) -> list[str]:
    """고른 문서 안에서 검색할 질문입니다. `both`이면 원래 질문과 이름을 뺀 질문 두 개입니다."""
    if options.document_name == "keep":
        return [query]
    matcher = get_document_matcher(store)
    if options.short_names:
        found = matcher.find_with_short_names(query)
        without_name = matcher.drop_short_names(query, found)
    else:
        without_name = matcher.drop_names(query, document_ids)
    if options.document_name == "drop" or without_name == query:
        return [without_name]
    return [query, without_name]


def _search_in_documents(
    query: str, store: FAISS, document_ids: list[str], options: RetrievalOptions
) -> list[ScoredDocument]:
    """문서마다 `mode`에 맞게 따로 검색하고, 문서별 1위, 2위 순으로 번갈아 담습니다."""
    embedding = None if options.mode == "bm25" else store._embed_query(query)
    bm25: dict[str, list[ScoredDocument]] = {name: [] for name in document_ids}
    if options.mode != "dense":
        index = get_bm25_index(store)
        for document, score in index.search(query, len(index.documents)):
            found = bm25.get(document.metadata["document_id"])
            if found is not None and len(found) < options.fetch_k:
                found.append((document, score))

    ranked_lists = []
    for document_id in document_ids:
        if options.mode == "bm25":
            ranked = bm25[document_id]
        else:
            ranked = _search_in_document_by_vector(
                store, embedding, document_id, options.fetch_k
            )
            if options.mode == "hybrid":
                ranked = _fuse(ranked, bm25[document_id], options)
        ranked_lists.append(ranked)

    # 1위 점수가 높은 문서부터 담습니다. 점수가 같으면 문서 이름 순입니다.
    ranked_lists.sort(
        key=lambda found: found[0][1] if found else -math.inf, reverse=True
    )
    merged = [
        pair for row in zip_longest(*ranked_lists) for pair in row if pair is not None
    ]
    return merged[: options.top_k]


def _dense_by_vector(
    store: FAISS, embedding: list[float], k: int, filter: dict | None = None
) -> list[ScoredDocument]:
    # 필터를 쓰면 FAISS가 후보 fetch_k개를 먼저 찾은 뒤 거르므로, 전체를 후보로 둡니다.
    found = store.similarity_search_with_score_by_vector(
        embedding, k=k, filter=filter, fetch_k=store.index.ntotal
    )
    return [(document, -float(distance)) for document, distance in found]


def _search_in_document_by_vector(
    store: FAISS, embedding: list[float], document_id: str, k: int
) -> list[ScoredDocument]:
    return _dense_by_vector(store, embedding, k, filter={"document_id": document_id})


def search_in_document(
    query: str, store: FAISS, document_id: str, k: int
) -> list[ScoredDocument]:
    """한 문서 안에서만 질문과 가까운 청크 k개를 찾습니다.

    R3 문서별 검색과 R4 메타데이터 필터(질문에서 찾은 문서로 범위 좁히기)가 함께 씁니다.
    문서에 청크가 k개보다 적으면 있는 만큼만 반환합니다.
    """
    return _search_in_document_by_vector(
        store, store._embed_query(query), document_id, k
    )


def limit_per_document(
    candidates: list[ScoredDocument], top_k: int, max_per_document: int
) -> list[ScoredDocument]:
    """점수 순 후보에서 문서당 청크 수를 제한하며 top_k개를 채웁니다."""
    counts: dict[str, int] = {}
    selected = []
    for document, score in _dedupe(candidates):
        document_id = document.metadata["document_id"]
        if counts.get(document_id, 0) >= max_per_document:
            continue
        counts[document_id] = counts.get(document_id, 0) + 1
        selected.append((document, score))
        if len(selected) == top_k:
            break
    return selected


def _dedupe(found: list[ScoredDocument]) -> list[ScoredDocument]:
    """같은 청크가 여러 번 나오면 처음(점수가 높은) 것만 남깁니다."""
    seen = set()
    unique = []
    for document, score in found:
        chunk_id = document.metadata["chunk_id"]
        if chunk_id not in seen:
            seen.add(chunk_id)
            unique.append((document, score))
    return unique


def reciprocal_rank_fusion(
    ranked_lists: list[list[ScoredDocument]],
    weights: list[float],
    k: int = 60,
) -> list[ScoredDocument]:
    """여러 검색 결과의 순위를 RRF로 합칩니다. 점수는 가중치 / (k + 순위)의 합입니다.

    원래 점수의 단위가 달라도(벡터 거리, BM25 점수) 순위만 쓰므로 바로 합칠 수 있습니다.
    점수가 같으면 먼저 나온 결과를 앞에 둡니다.
    """
    if len(ranked_lists) != len(weights):
        raise ValueError("검색 결과 목록과 가중치 수가 같아야 합니다.")
    scores: dict[str, float] = {}
    documents: dict[str, Document] = {}
    for weight, ranked in zip(weights, ranked_lists, strict=True):
        for rank, (document, _) in enumerate(_dedupe(ranked), 1):
            chunk_id = document.metadata["chunk_id"]
            scores[chunk_id] = scores.get(chunk_id, 0.0) + weight / (k + rank)
            documents.setdefault(chunk_id, document)
    return sorted(
        ((documents[chunk_id], score) for chunk_id, score in scores.items()),
        key=lambda pair: pair[1],
        reverse=True,
    )


def _search_with_bm25(
    query: str, store: FAISS, options: RetrievalOptions
) -> list[ScoredDocument]:
    """BM25 단독 또는 dense + BM25 순위 합치기(R1)입니다."""
    bm25 = get_bm25_index(store).search(query, options.fetch_k)
    if options.mode == "bm25":
        return bm25[: options.top_k]
    dense = _dense_by_vector(store, store._embed_query(query), options.fetch_k)
    return _fuse(dense, bm25, options)[: options.top_k]


def _fuse(
    dense: list[ScoredDocument], bm25: list[ScoredDocument], options: RetrievalOptions
) -> list[ScoredDocument]:
    return reciprocal_rank_fusion(
        [dense, bm25],
        [options.dense_weight, 1 - options.dense_weight],
        k=options.rrf_k,
    )
