"""OpenAI 임베딩 모델을 준비합니다."""

from typing import Any

from langchain_openai import OpenAIEmbeddings


def create_embeddings(config: dict[str, Any]) -> OpenAIEmbeddings:
    """청크와 질문에 함께 쓸 임베딩 객체를 반환합니다."""
    embedding = config["embedding"]
    if embedding["provider"] != "openai":
        raise ValueError(f"지원하지 않는 provider: {embedding['provider']}")
    return OpenAIEmbeddings(model=embedding["model"])
