"""인덱스에서 질문과 가까운 청크를 찾습니다."""

from typing import Any

from langchain_community.vectorstores import FAISS


def retrieve_documents(
    query: str, store: FAISS, config: dict[str, Any]
) -> dict[str, Any]:
    """검색 결과를 query와 hits 형식으로 반환합니다."""
    query = query.strip()
    if not query:
        return {"query": query, "hits": []}

    found = store.similarity_search_with_score(query, k=config["retrieval"]["top_k"])
    hits = [
        {
            "rank": rank,
            "chunk_id": document.metadata["chunk_id"],
            "document_id": document.metadata["document_id"],
            "text": document.page_content,
            # FAISS 값은 거리이므로, 클수록 관련 있도록 부호를 바꿉니다.
            "score": -float(distance),
            "metadata": dict(document.metadata),
        }
        for rank, (document, distance) in enumerate(found, 1)
    ]
    return {"query": query, "hits": hits}
