"""FAISS 인덱스를 만들고 저장하고 불러옵니다."""

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from bid_mate.config import ROOT
from bid_mate.preprocessing.build import database_for
from bid_mate.preprocessing.parsed import check_parsed_dbs

PARSED_DB_FILES = ("preprocessing/parsed.py", "chunking/split.py")
# 청킹 옵션을 켰을 때만 키에 넣는 코드. 켜지 않은 설정의 인덱스 폴더 이름은 바뀌지 않습니다.
CHUNK_FILE = "chunking/chunk.py"
TABLES_FILE = "chunking/tables.py"
HEADING_FILE = "chunking/heading.py"


def search_db_paths(config: dict[str, Any]) -> list[Path]:
    """문서 로딩과 색인 선택에서 동일한 형식별 DB를 사용한다."""
    paths = config["data"].get("parsed_dbs")
    if not paths:
        paths = [database_for("document.hwp"), database_for("document.pdf")]
    return paths


def get_index_dir(config: dict[str, Any]) -> Path:
    """파싱 DB와 청킹·임베딩 설정으로 검색 색인 경로를 정한다."""
    paths = search_db_paths(config)
    check_parsed_dbs(paths)
    data_hash = [_file_hash(path) for path in paths]
    package_dir = Path(__file__).resolve().parents[1]
    key = {
        "data": data_hash,
        "selected_files": sorted(config["data"].get("selected_files") or []),
        "chunking": config["chunking"],
        "embedding": config["embedding"],
        "code": [
            (package_dir / name).read_text(encoding="utf-8") for name in PARSED_DB_FILES
        ],
    }
    chunking = config["chunking"]
    extra = []
    if chunking.get("html_tables"):
        extra += [CHUNK_FILE, TABLES_FILE]
    if chunking.get("strategy", "recursive") != "recursive":
        extra += [CHUNK_FILE, HEADING_FILE]
    for name in dict.fromkeys(extra):
        key["code"].append((package_dir / name).read_text(encoding="utf-8"))
    digest = hashlib.sha256(
        json.dumps(key, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return ROOT / "data" / "index" / digest[:12]


def _file_hash(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def load_index(index_dir: Path, embeddings: Embeddings) -> FAISS | None:
    """저장된 인덱스가 있으면 불러오고, 없으면 None을 반환합니다."""
    if not (index_dir / "meta.json").is_file():
        return None
    # pickle을 읽으므로 이 컴퓨터에서 직접 만든 인덱스만 불러와야 합니다.
    store = FAISS.load_local(
        str(index_dir), embeddings, allow_dangerous_deserialization=True
    )
    # BM25가 형태소 분석 결과를 같은 폴더에 저장할 때 씁니다(bm25.py).
    store.index_dir = index_dir
    return store


def build_index(
    chunks: list[dict[str, Any]], embeddings: Embeddings, index_dir: Path
) -> FAISS:
    """청크를 임베딩해 인덱스를 만들고 저장합니다."""
    if not chunks:
        raise ValueError("인덱스를 만들 청크가 없습니다.")

    documents = [
        Document(
            page_content=chunk["text"],
            metadata={
                **chunk["metadata"],
                "chunk_id": chunk["chunk_id"],
                "document_id": chunk["document_id"],
            },
        )
        for chunk in chunks
    ]

    started = time.perf_counter()
    store = FAISS.from_documents(
        documents, embeddings, ids=[chunk["chunk_id"] for chunk in chunks]
    )
    elapsed = time.perf_counter() - started

    store.save_local(str(index_dir))
    # meta.json은 저장이 끝났다는 표시이므로 마지막에 씁니다.
    meta = {
        "chunk_count": len(chunks),
        "dimension": store.index.d,
        "indexing_seconds": round(elapsed, 2),
    }
    (index_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    store.index_dir = index_dir
    return store
