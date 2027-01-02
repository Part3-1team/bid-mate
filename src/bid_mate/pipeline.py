"""인덱스 준비와 질문 응답 흐름을 연결합니다."""

import time
from datetime import datetime
from pathlib import Path
from typing import Any

from langchain_community.vectorstores import FAISS

from bid_mate.chunking.chunk import chunk_documents
from bid_mate.config import should_save_results
from bid_mate.embedding.openai import create_embeddings
from bid_mate.generation.context import source_label
from bid_mate.generation.cost import estimate_cost
from bid_mate.generation.openai import generate_answer, generation_features
from bid_mate.generation.previous import answer_from_previous
from bid_mate.generation.small_talk import DEFAULT_REPLY, small_talk_reply
from bid_mate.preprocessing.parsed import load_parsed_documents
from bid_mate.retrieval.index import (
    build_index,
    get_index_dir,
    load_index,
    search_db_paths,
)
from bid_mate.retrieval.rewrite import rewrite_question
from bid_mate.retrieval.route import route_question
from bid_mate.retrieval.search import retrieve_documents
from bid_mate.run_records import append_record, create_run_file


def prepare_index(config: dict[str, Any]) -> FAISS:
    """저장된 인덱스를 불러오고, 없으면 문서를 읽어 새로 만듭니다."""
    index_dir = get_index_dir(config)
    embeddings = create_embeddings(config)
    store = load_index(index_dir, embeddings)
    if store is None:
        chunks = chunk_documents(load_documents(config), config)
        store = build_index(chunks, embeddings, index_dir)
    return store


def load_documents(config: dict[str, Any]) -> list[dict[str, Any]]:
    """검색에 채택된 파싱 결과만 읽는다."""
    return load_parsed_documents(
        search_db_paths(config), config["data"].get("selected_files")
    )


def answer_question(
    question: str,
    store: FAISS | None,
    config: dict[str, Any],
    *,
    history: tuple[str, str] | None = None,
    hits: list[dict[str, Any]] | None = None,
    include_details: bool = False,
    run_path: Path | None = None,
    record: bool = True,
) -> dict[str, Any]:
    """검색하고 답변한 뒤 실행 기록을 남깁니다.

    평가 시에는 검색 순서와 실제 참고 청크, 전체 응답 시간을 함께 반환합니다.
    `hits`를 넘기면 검색하지 않고 그 목록을 근거로 답합니다(빈 목록도 그대로 씁니다).
    이때 `store`는 쓰지 않으므로 None이어도 됩니다.

    `retrieval.query_route: llm`이면 검색이 필요한지 먼저 판단하고 결과를 `route`에
    남깁니다. 대화를 이어 갈 때 다음 질문의 `history`는 `next_history`로 만듭니다.
    """
    save_results = should_save_results(config)
    started = time.perf_counter()
    generation_question = question
    generation_history = None
    history_mode = generation_features(config.get("generation", {}))["history_mode"]
    if history is not None:
        previous_question, previous_answer = history
        if history_mode == "messages":
            generation_history = [history]
        else:
            generation_question = (
                f"이전 질문: {previous_question}\n"
                f"이전 답변: {previous_answer}\n"
                f"후속 질문: {question}"
            )
    route = None
    if hits is None and config.get("retrieval", {}).get("query_route") == "llm":
        route = route_question(question, history, store, config)
    action = route["action"] if route else "search"
    rewrite = None
    if action != "search":
        hits = []
    elif hits is None:
        rewrite = rewrite_follow_up(question, history, config)
        search_query = (
            rewrite["query"] if rewrite else build_search_query(question, history)
        )
        hits = retrieve_documents(search_query, store, config)["hits"]
    if action == "chat":
        answer = small_talk_reply(question) or DEFAULT_REPLY
        result = {"answer": answer, "sources": [], "usage": {}, "seconds": 0.0}
    elif action == "previous":
        result = answer_from_previous(question, history[1], config["generation"])
    elif generation_history is None:
        result = generate_answer(generation_question, hits, config)
    else:
        result = generate_answer(
            generation_question, hits, config, history=generation_history
        )
    if route:
        result["route"] = route
    if rewrite:
        result["rewrite"] = rewrite
    if include_details:
        result["contexts"] = [hit["text"] for hit in hits]
        result["ranked_sources"] = [hit["document_id"] for hit in hits]
        result["latency"] = time.perf_counter() - started
    if save_results and record:
        _log_run(question, hits, result, config, run_path or create_run_file())

    return result


def next_history(
    question: str, history: tuple[str, str] | None, result: dict[str, Any]
) -> tuple[str, str] | None:
    """`answer_question`의 결과로 다음 질문에 넘길 `history`를 만듭니다.

    질문 재작성(R5)은 바로 앞 질문만 보므로, "그 사업의 예산은?"이나 "요약해줘"를 그대로
    넘기면 그다음 질문에서 사업명을 잃습니다. 그래서 사업명이 든 질문을 남깁니다.
    """
    action = result.get("route", {}).get("action", "search")
    if action == "chat":
        return history
    if action == "previous" and history is not None:
        return history[0], result["answer"]
    rewrite = result.get("rewrite")
    # 재작성에 실패하면 두 질문을 이어 붙인 글이라, 사업명은 그대로 남습니다.
    return (rewrite["query"] if rewrite else question), result["answer"]


def build_search_query(question: str, history: tuple[str, str] | None = None) -> str:
    """검색에 쓸 질문을 만듭니다. 후속 질문이면 앞 질문을 이어 붙입니다.

    이전 답변은 검색에 쓰지 않으므로, 생성 없이 검색만 할 때도 결과가 같습니다.
    """
    if history is None:
        return question
    return f"{history[0]} {question}"


def rewrite_follow_up(
    question: str, history: tuple[str, str] | None, config: dict[str, Any]
) -> dict[str, Any] | None:
    """`retrieval.query_rewrite: llm`이면 후속 질문을 완전한 질문으로 다시 씁니다.

    첫 질문이거나 설정이 꺼져 있으면 LLM을 호출하지 않고 None을 반환합니다.
    """
    # 잘못된 값은 설정을 읽을 때(get_retrieval_options) 이미 오류로 알립니다.
    mode = config.get("retrieval", {}).get("query_rewrite", "concat")
    if history is None or mode != "llm":
        return None
    return rewrite_question(question, history[0], config["generation"])


def retrieve_for_evaluation(
    question: str,
    store: FAISS,
    config: dict[str, Any],
    *,
    history: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """답변을 만들지 않고 검색만 해서 채점에 필요한 값을 반환합니다.

    `answer_question`과 같은 검색 질문·출처 형식을 써서, 두 결과의 검색 지표를
    그대로 비교할 수 있습니다. 답변 생성 API는 호출하지 않습니다. 질문 재작성을 켜면
    후속 질문에서만 LLM을 한 번 호출하고, 그 시간도 검색 시간에 넣습니다.
    """
    started = time.perf_counter()
    rewrite = rewrite_follow_up(question, history, config)
    search_query = (
        rewrite["query"] if rewrite else build_search_query(question, history)
    )
    hits = retrieve_documents(search_query, store, config)["hits"]
    elapsed = time.perf_counter() - started
    return {
        **({"rewrite": rewrite} if rewrite else {}),
        # 출처 이름은 생성 단계와 같은 형식이어야 source_recall 채점이 맞습니다.
        "sources": list(dict.fromkeys(source_label(hit) for hit in hits)),
        "contexts": [hit["text"] for hit in hits],
        "ranked_sources": [hit["document_id"] for hit in hits],
        "retrieval_seconds": round(elapsed, 4),
    }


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
        # parsed_dbs를 지정하지 않으면 기본 HWP·PDF 파싱 DB를 읽습니다.
        "parsed_dbs": [Path(p).name for p in search_db_paths(config)],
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
    if "route" in result:
        record["route"] = result["route"]
    if "rewrite" in result:
        record["rewrite"] = result["rewrite"]
    if "citations" in result:
        record["citations"] = result["citations"]
    append_record(run_path, record)
