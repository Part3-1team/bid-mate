"""인덱스의 청크를 단어(형태소) 일치로 찾는 BM25 검색기입니다.

임베딩 API를 쓰지 않고 FAISS 인덱스에 저장된 청크를 그대로 읽으므로, 인덱스를 다시
만들 필요가 없습니다. 한국어는 조사와 어미가 붙어 띄어쓰기로 나누면 같은 단어도 달라져
kiwipiepy로 형태소를 나눈 뒤 rank-bm25로 점수를 매깁니다.
"""

import re
from collections.abc import Iterable
from functools import lru_cache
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


class Bm25Index:
    """FAISS 인덱스에 담긴 청크로 만든 BM25 검색기입니다."""

    def __init__(self, documents: list[Document]) -> None:
        # 라이브러리를 읽는 데 몇 초가 걸려 BM25를 쓸 때만 불러옵니다.
        from rank_bm25 import BM25Okapi

        self.documents = documents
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
    """FAISS 인덱스의 청크로 BM25 검색기를 만들고 다음 질문부터 재사용합니다."""
    index = _indexes.get(store)
    if index is None:
        ids = store.index_to_docstore_id
        index = Bm25Index([store.docstore.search(ids[i]) for i in sorted(ids)])
        _indexes[store] = index
    return index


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
