"""인덱스의 청크를 단어(형태소) 일치로 찾는 BM25 검색기입니다.

임베딩 API를 쓰지 않고 FAISS 인덱스에 저장된 청크를 그대로 읽으므로, 인덱스를 다시
만들 필요가 없습니다. 한국어는 조사와 어미가 붙어 띄어쓰기로 나누면 같은 단어도 달라져
kiwipiepy로 형태소를 나눈 뒤 rank-bm25로 점수를 매깁니다.

문서 100개의 형태소 분석은 몇 분이 걸려, 결과를 인덱스 폴더에 저장해 두고 다시 씁니다.
"""

import gzip
import hashlib
import json
import os
import re
import warnings
from collections.abc import Iterable
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING
from weakref import WeakKeyDictionary

from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document

if TYPE_CHECKING:
    from kiwipiepy import Kiwi

# 표의 HTML 태그(td, tr 등)가 검색 단어가 되지 않게 뺍니다. `<표 1>` 같은 본문은 남깁니다.
HTML_TAG = re.compile(r"</?[a-zA-Z][^<>]*>")
# 뜻이 있는 품사만 씁니다. 조사, 어미, 문장부호는 뺍니다.
# 명사(N), 동사·형용사(VV, VA), 어근(XR), 영문·한자·숫자(SL, SH, SN), 날짜·번호·주소(W_)
CONTENT_TAGS = ("N", "VV", "VA", "XR", "SL", "SH", "SN", "W_")
# 인덱스 폴더에 저장하는 형태소 분석 결과입니다. 지워도 다음 실행 때 다시 만듭니다.
TOKENS_FILE = "bm25_tokens.json.gz"


class Bm25Index:
    """FAISS 인덱스에 담긴 청크로 만든 BM25 검색기입니다."""

    def __init__(
        self, documents: list[Document], tokens: list[list[str]] | None = None
    ) -> None:
        # 라이브러리를 읽는 데 몇 초가 걸려 BM25를 쓸 때만 불러옵니다.
        from rank_bm25 import BM25Okapi

        self.documents = documents
        if tokens is None:
            tokens = tokenize_texts(document.page_content for document in documents)
        # 단어가 하나도 없으면 평균 길이가 0이 되어 점수를 계산할 수 없습니다.
        self._bm25 = BM25Okapi(tokens) if any(tokens) else None

    def search(self, query: str, k: int) -> list[tuple[Document, float]]:
        """BM25 점수가 높은 청크를 최대 k개 반환합니다. 겹치는 단어가 없으면 뺍니다."""
        query_tokens = tokenize_texts([query])[0]
        if self._bm25 is None or not query_tokens:
            return []
        scores = self._bm25.get_scores(query_tokens)
        # 점수가 같으면 인덱스에 담긴 순서를 지켜 실행할 때마다 결과가 같게 합니다.
        order = (-scores).argsort(kind="stable")[:k]
        return [(self.documents[i], float(scores[i])) for i in order if scores[i] > 0]


# 형태소 분석이 오래 걸려 인덱스마다 한 번만 만듭니다. 인덱스가 사라지면 함께 지워집니다.
_indexes: WeakKeyDictionary[FAISS, Bm25Index] = WeakKeyDictionary()


def get_bm25_index(store: FAISS) -> Bm25Index:
    """FAISS 인덱스의 청크로 BM25 검색기를 만들고 다음 질문부터 재사용합니다.

    저장된 인덱스(`store.index_dir`가 있음)면 형태소 분석 결과도 그 폴더에서 읽습니다.
    """
    index = _indexes.get(store)
    if index is None:
        ids = store.index_to_docstore_id
        documents = [store.docstore.search(ids[i]) for i in sorted(ids)]
        index_dir = getattr(store, "index_dir", None)
        tokens = _load_or_create_tokens(documents, index_dir) if index_dir else None
        index = Bm25Index(documents, tokens)
        _indexes[store] = index
    return index


def _load_or_create_tokens(
    documents: list[Document], index_dir: Path
) -> list[list[str]]:
    """저장된 형태소 분석 결과를 읽고, 없거나 조건이 다르면 새로 만들어 저장합니다."""
    texts = [document.page_content for document in documents]
    key = _tokens_key(texts)
    path = index_dir / TOKENS_FILE
    try:
        with gzip.open(path, "rt", encoding="utf-8") as file:
            saved = json.load(file)
        if saved["key"] == key:
            return saved["tokens"]
    except (OSError, EOFError, ValueError, KeyError, TypeError):
        pass  # 파일이 없거나 저장하다 끊긴 경우입니다. 아래에서 새로 만듭니다.

    tokens = tokenize_texts(texts)
    # 저장하다 끊겨도 깨진 파일이 남지 않도록 다 쓴 뒤에 이름을 바꿉니다.
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        with gzip.open(temporary, "wt", encoding="utf-8", compresslevel=6) as file:
            json.dump({"key": key, "tokens": tokens}, file, ensure_ascii=False)
        temporary.replace(path)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        warnings.warn(f"BM25 분석 결과를 저장하지 못했습니다: {error}", stacklevel=2)
    return tokens


def _tokens_key(texts: list[str]) -> str:
    """청크 본문, 형태소 분석기 버전, 이 파일의 코드가 같을 때만 같은 값을 반환합니다."""
    parts = [
        Path(__file__).read_text(encoding="utf-8"),
        version("kiwipiepy"),
        version("kiwipiepy_model"),
        texts,
    ]
    encoded = json.dumps(parts, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def tokenize_texts(texts: Iterable[str]) -> list[list[str]]:
    """글마다 검색에 쓸 단어 목록을 만듭니다. 영문은 소문자로 맞춥니다."""
    cleaned = [HTML_TAG.sub(" ", text) for text in texts]
    return [
        [token.form.lower() for token in tokens if token.tag.startswith(CONTENT_TAGS)]
        for tokens in _get_kiwi().tokenize(cleaned)
    ]


@lru_cache(maxsize=1)
def _get_kiwi() -> "Kiwi":
    from kiwipiepy import Kiwi

    return Kiwi()
