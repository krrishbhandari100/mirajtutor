"""
Semantic retrieval glue between storage and the LLM prompt.

The public entry point is ``retrieve_and_format``, which:
  1. Embeds the user question.
  2. Ranks stored chunks by cosine similarity.
  3. Builds a grounded context string plus a citation list.

If semantic retrieval returns nothing (empty doc, zero-norm vectors, missing
embeddings), callers should fall back to the keyword-based
``_retrieve_document_context`` already present in main.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from llm_factory import get_embeddings
from storage import DocumentChunk, retrieve_semantic


MAX_SNIPPET_CHARS = 320


@dataclass
class Citation:
    doc_name: str
    page: int
    snippet: str


def _truncate_snippet(text: str, max_len: int = MAX_SNIPPET_CHARS) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_len:
        return text
    mid = max_len // 2
    # Try to break at a sentence boundary near the middle for readability.
    cutoff = text.rfind(". ", 0, mid + 20)
    if cutoff > mid - 40:
        return text[: cutoff + 1] + f"... (page {text.find('. ', mid)})"
    return text[:max_len] + "..."


async def embed_query(query: str) -> list[float] | None:
    """Embed a single user question. Returns None on failure."""
    try:
        emb = await get_embeddings().aembed_documents([query])
        if emb and len(emb) > 0 and isinstance(emb[0], list):
            return emb[0]
    except Exception as exc:
        print(f"⚠️ embed_query failed: {exc}")
    return None


async def retrieve_and_format(
    doc_id: str,
    query: str,
    *,
    top_k: int | None = None,
) -> dict[str, Any]:
    """
    Retrieve top-k relevant chunks for *query* inside *doc_id* and format them
    into a prompt-friendly context block plus citations.

    Returns
    -------
    dict with keys:
        - page_numbers  : list[int]  sorted unique pages hit
        - images        : list[str]  (caller populates from existing renderer)
        - text          : str        grounded context suitable for prompt injection
        - citations     : list[Citation]
        - chunk_count   : int
    """
    top_k = top_k or settings.retrieval_top_k

    qvec = await embed_query(query)
    if qvec is None:
        return _empty_result()

    ranked = await retrieve_semantic(doc_id, qvec, top_k=top_k)
    if not ranked:
        return _empty_result()

    lines: list[str] = []
    citations: list[Citation] = []
    page_numbers: set[int] = set()

    for chunk, score in ranked:
        snippet = _truncate_snippet(chunk.text)
        page_numbers.add(chunk.page)
        lines.append(f"[Score {score:.3f}] PDF page {chunk.page} ({chunk.doc_name}): {snippet}")
        citations.append(Citation(
            doc_name=chunk.doc_name,
            page=chunk.page,
            snippet=snippet,
        ))

    header = (
        f"RETRIEVED FROM YOUR DOCUMENT '{ranked[0][0].doc_name}': "
        f"{len(page_numbers)} page(s) found relevant."
    )
    body = "\n\n".join(lines)

    return {
        "page_numbers": sorted(page_numbers),
        "images": [],          # populated by main.py's render_pdf_page where needed
        "text": f"{header}\n\n{body}",
        "citations": citations,
        "chunk_count": len(ranked),
    }


def _empty_result() -> dict[str, Any]:
    return {
        "page_numbers": [],
        "images": [],
        "text": "",
        "citations": [],
        "chunk_count": 0,
    }
