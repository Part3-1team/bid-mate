"""인덱스 준비와 질문 응답 흐름을 연결합니다."""

import time
from datetime import datetime
from pathlib import Path
from typing import Any

from langchain_community.vectorstores import FAISS

from bid_mate.chunking.split import split_documents
from bid_mate.config import should_save_results
from bid_mate.embedding.openai import create_embeddings
from bid_mate.generation.cost import estimate_cost
from bid_mate.generation.openai import generate_answer, generation_features
from bid_mate.preprocessing.parse import parse_documents
from bid_mate.preprocessing.parsed import load_parsed_documents
from bid_mate.retrieval.index import build_index, get_index_dir, load_index
from bid_mate.retrieval.search import retrieve_documents
from bid_mate.run_records import append_record, create_run_file


def prepare_index(config: dict[str, Any]) -> FAISS:
    """저장된 인덱스를 불러오고, 없으면 문서를 읽어 새로 만듭니다."""
    embeddings = create_embeddings(config)
    index_dir = get_index_dir(config)
    store = load_index(index_dir, embeddings)
    if store is None:
        chunks = split_documents(load_documents(config), config)
        store = build_index(chunks, embeddings, index_dir)
    return store


def load_documents(config: dict[str, Any]) -> list[dict[str, Any]]:
    """`data.parsed_dbs`가 있으면 파싱 결과 DB를, 없으면 ZIP을 직접 파싱해 읽습니다."""
    data = config["data"]
    if data.get("parsed_dbs"):
        return load_parsed_documents(data["parsed_dbs"], data.get("selected_files"))
    return parse_documents(config)


def answer_question(
    question: str,
    store: FAISS,
    config: dict[str, Any],
    *,
    history: tuple[str, str] | None = None,
    include_details: bool = False,
    run_path: Path | None = None,
    record: bool = True,
) -> dict[str, Any]:
    """검색하고 답변한 뒤 실행 기록을 남깁니다.

    평가 시에는 검색 순서와 실제 참고 청크, 전체 응답 시간을 함께 반환합니다.
    """
    save_results = should_save_results(config)
    started = time.perf_counter()
    search_query = question
    generation_question = question
    generation_history = None
    history_mode = generation_features(config.get("generation", {}))["history_mode"]
    if history is not None:
        previous_question, previous_answer = history
        search_query = f"{previous_question} {question}"
        if history_mode == "messages":
            generation_history = [history]
        else:
            generation_question = (
                f"이전 질문: {previous_question}\n"
                f"이전 답변: {previous_answer}\n"
                f"후속 질문: {question}"
            )
    hits = retrieve_documents(search_query, store, config)["hits"]
    if generation_history is None:
        result = generate_answer(generation_question, hits, config)
    else:
        result = generate_answer(
            generation_question, hits, config, history=generation_history
        )
    if include_details:
        result["contexts"] = [hit["text"] for hit in hits]
        result["ranked_sources"] = [hit["document_id"] for hit in hits]
        result["latency"] = time.perf_counter() - started
    if save_results and record:
        _log_run(question, hits, result, config, run_path or create_run_file())

    return result


def _log_run(
    question: str,
    hits: list[dict[str, Any]],
    result: dict[str, Any],
    config: dict[str, Any],
    run_path: Path,
) -> None:
    """본문과 답변을 빼고 설정, 검색 결과, 시간, 토큰 수를 기록합니다."""
    record = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "question": question,
        "config_file": config.get("config_file"),
        "selected_files": config["data"].get("selected_files") or [],
        # 어느 파싱 결과로 검색했는지 남깁니다. 없으면 ZIP을 직접 파싱한 실행입니다.
        "parsed_dbs": [Path(p).name for p in config["data"].get("parsed_dbs") or []],
        "settings": {
            name: config[name]
            for name in ("chunking", "embedding", "retrieval", "generation")
        },
        "hits": [
            {"chunk_id": hit["chunk_id"], "score": round(hit["score"], 6)}
            for hit in hits
        ],
        "generation_seconds": result["seconds"],
        "usage": result["usage"],
        "cost_usd": estimate_cost(result["usage"], config["generation"]),
    }
    if "citations" in result:
        record["citations"] = result["citations"]
    append_record(run_path, record)
