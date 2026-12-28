"""API 호출 없이 확인하는 베이스라인 테스트."""

import pytest

from bid_mate.chunking.split import split_documents
from bid_mate.config import load_config
from bid_mate.generation.openai import generate_answer
from bid_mate.retrieval.search import retrieve_documents

CONFIG = {"chunking": {"chunk_size": 50, "chunk_overlap": 10}}


def _document(document_id: str, text: str) -> dict:
    return {"document_id": document_id, "text": text, "metadata": {"page": 0}}


def test_chunk_ids_are_numbered_per_document() -> None:
    documents = [_document("a.pdf", "가" * 60), _document("b.pdf", "나")]
    chunks = split_documents(documents, CONFIG)
    assert [chunk["chunk_id"] for chunk in chunks] == [
        "a.pdf__0001",
        "a.pdf__0002",
        "b.pdf__0001",
    ]


def test_empty_documents_make_no_chunks() -> None:
    assert split_documents([], CONFIG) == []


def test_blank_query_returns_no_hits() -> None:
    assert retrieve_documents("   ", None, {})["hits"] == []


def test_no_hits_does_not_call_model() -> None:
    assert generate_answer("질문", [], {})["sources"] == []


def test_overlap_must_be_smaller_than_size(tmp_path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text(
        "data: {}\nembedding: {}\nretrieval: {}\ngeneration: {}\n"
        "chunking: {chunk_size: 10, chunk_overlap: 10}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="chunk_overlap"):
        load_config(path)
