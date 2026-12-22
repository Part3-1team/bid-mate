"""페이지 단위 문서를 청크로 나눕니다."""

from collections import Counter
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter


def split_documents(
    documents: list[dict[str, Any]], config: dict[str, Any]
) -> list[dict[str, Any]]:
    """글자 수 기준으로 나누고 문서별 순번으로 chunk_id를 붙입니다."""
    chunking = config["chunking"]
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunking["chunk_size"],
        chunk_overlap=chunking["chunk_overlap"],
    )

    counts: Counter[str] = Counter()
    chunks = []
    for document in documents:
        document_id = document["document_id"]
        for text in splitter.split_text(document["text"]):
            counts[document_id] += 1
            chunks.append(
                {
                    "chunk_id": f"{document_id}__{counts[document_id]:04d}",
                    "document_id": document_id,
                    "text": text,
                    "metadata": dict(document["metadata"]),
                }
            )
    return chunks
