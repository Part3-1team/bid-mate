"""OpenAI 또는 로컬 임베딩 모델을 준비합니다."""

from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_openai import OpenAIEmbeddings


def create_embeddings(config: dict[str, Any]) -> Embeddings:
    """청크와 질문에 함께 쓸 임베딩 객체를 반환합니다."""
    embedding = config["embedding"]
    provider = embedding["provider"]
    if provider == "openai":
        return OpenAIEmbeddings(model=embedding["model"])
    if provider == "local":
        return _create_local_embeddings(embedding["model"])
    raise ValueError(f"지원하지 않는 provider: {provider}")


def _create_local_embeddings(model: str) -> Embeddings:
    """Hugging Face 모델을 이 컴퓨터에서 실행합니다. GPU가 있으면 GPU를 씁니다."""
    # 선택 설치 패키지이므로 local일 때만 불러옵니다.
    from langchain_huggingface import HuggingFaceEmbeddings

    try:
        return HuggingFaceEmbeddings(
            model=model,
            # OpenAI 임베딩처럼 벡터 길이를 1로 맞춰 거리 비교 기준을 같게 합니다.
            encode_kwargs={"normalize_embeddings": True},
            query_encode_kwargs={"normalize_embeddings": True},
        )
    except ImportError as error:
        raise ValueError(
            "로컬 임베딩 패키지가 없습니다. "
            "uv sync --locked --group local을 실행하세요."
        ) from error
