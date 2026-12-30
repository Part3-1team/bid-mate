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
from bid_mate.preprocessing.parsed import check_parsed_dbs

# 이 코드가 바뀌면 청크가 달라질 수 있어 인덱스를 새로 만듭니다.
PIPELINE_FILES = ("preprocessing/parse.py", "chunking/split.py")


PARSED_DB_FILES = ("preprocessing/parsed.py", "chunking/split.py")
# 청킹 옵션을 켰을 때만 키에 넣는 코드. 켜지 않은 설정의 인덱스 폴더 이름은 바뀌지 않습니다.
CHUNK_FILE = "chunking/chunk.py"
TABLES_FILE = "chunking/tables.py"
HEADING_FILE = "chunking/heading.py"


def get_index_dir(config: dict[str, Any]) -> Path:
    """데이터·파싱·청킹·임베딩 설정에 따라 다른 폴더 경로를 반환합니다.

    `data.parsed_dbs`가 있으면 ZIP 대신 파싱 결과 DB의 해시로 폴더를 나눕니다.
    없을 때의 폴더 이름은 기존과 같아서, 이미 만든 인덱스를 그대로 씁니다.
    """
    parsed_dbs = config["data"].get("parsed_dbs")
    if parsed_dbs:
        check_parsed_dbs(parsed_dbs)
        data_hash: str | list[str] = [_file_hash(path) for path in parsed_dbs]
        code_files = PARSED_DB_FILES
    else:
        data_hash = _file_hash(config["data"]["zip_path"])
        code_files = PIPELINE_FILES

    package_dir = Path(__file__).resolve().parents[1]
    key = {
        "data": data_hash,
        "selected_files": sorted(config["data"].get("selected_files") or []),
        "chunking": config["chunking"],
        "embedding": config["embedding"],
        "code": [
            (package_dir / name).read_text(encoding="utf-8") for name in code_files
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
