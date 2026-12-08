"""
Factory helpers for LangChain LLM and Embedding clients.

Returns a fresh instance each call so callers can tune per-request if needed.
All callers live in api/; imports are lazy at module level to keep startup fast.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_ollama import ChatOllama, OllamaEmbeddings


def get_chat_llm(
    *,
    temperature: float | None = None,
    num_predict: int | None = None,
    model: str | None = None,
) -> "ChatOllama":
    """Return a ChatOllama bound to the configured chat model."""
    from langchain_ollama import ChatOllama
    from config import settings

    return ChatOllama(
        model=model or settings.chat_model,
        base_url=settings.ollama_base_url,
        temperature=temperature if temperature is not None else settings.chat_temperature,
        num_predict=num_predict if num_predict is not None else settings.chat_num_predict,
    )


def get_embeddings(
    *,
    model: str | None = None,
) -> "OllamaEmbeddings":
    """Return an OllamaEmbeddings bound to the configured embedding model."""
    from langchain_ollama import OllamaEmbeddings
    from config import settings

    return OllamaEmbeddings(
        model=model or settings.embedding_model,
        base_url=settings.ollama_base_url,
    )
