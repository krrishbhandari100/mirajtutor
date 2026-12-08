"""
Async CRUD over DocumentChunk rows.

All functions are async because they run inside FastAPI/Socket.IO event loops.
Uses the same engine as Collection.py (shared DATABASE_URL).
"""

from __future__ import annotations

import json
import math
import uuid
from typing import Any

from Collection import engine
from sqlmodel import Field, SQLModel, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import Column, String

from config import settings


# ── Model (mirrors Collection.DocumentChunk to avoid circular imports) ──────


class DocumentChunk(SQLModel, table=True):
    """One embedding-ready text fragment tied to its parent document."""

    __tablename__ = "document_chunks"

    chunk_id: str | None = Field(default=None, primary_key=True)
    doc_id: str
    doc_name: str
    page: int
    text: str
    # Stored as a JSON stringified list of floats to stay driver-agnostic.
    embedding: str = Field(sa_column=Column(String, nullable=False))


async def init_chunks_table():
    """Create the document_chunks table if it does not exist yet."""
    from Collection import engine
    async with engine.begin() as conn:
        await conn.run_sync(DocumentChunk.metadata.create_all)


async def remove_doc_chunks(session: AsyncSession, doc_id: str) -> int:
    """Delete all chunks belonging to *doc_id*. Returns number removed."""
    from Collection import engine
    async with AsyncSession(engine) as sess:
        stmt = select(DocumentChunk).where(DocumentChunk.doc_id == doc_id)
        result = await sess.execute(stmt)
        rows = result.scalars().all()
        for row in rows:
            await sess.delete(row)
        await sess.commit()
    return len(rows)


async def upsert_chunks(session: AsyncSession, chunks: list[DocumentChunk]) -> None:
    """Bulk-insert or update chunks. Existing rows with the same chunk_id are left alone."""
    if not chunks:
        return
    from Collection import engine
    async with AsyncSession(engine) as sess:
        existing_ids_stmt = select(DocumentChunk.chunk_id).where(
            DocumentChunk.chunk_id.in_([c.chunk_id for c in chunks])
        )
        existing_result = await sess.execute(existing_ids_stmt)
        existing_ids = set(existing_result.scalars().all())
        new_chunks = [c for c in chunks if c.chunk_id not in existing_ids]
        if new_chunks:
            sess.add_all(new_chunks)
            await sess.commit()


async def get_chunks_for_doc(session: AsyncSession, doc_id: str) -> list[DocumentChunk]:
    async with AsyncSession(engine) as sess:
        stmt = select(DocumentChunk).where(DocumentChunk.doc_id == doc_id).order_by(DocumentChunk.page)
        result = await sess.execute(stmt)
        return list(result.scalars().all())


# ── Cosine helper ────────────────────────────────────────────────────────────


def _parse_embedding(raw: str) -> list[float] | None:
    try:
        vals = json.loads(raw)
        if isinstance(vals, list) and all(isinstance(v, (int, float)) for v in vals):
            return [float(v) for v in vals]
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    return None


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


# ── Semantic retrieve ────────────────────────────────────────────────────────


async def retrieve_semantic(
    doc_id: str,
    query_vector: list[float],
    *,
    top_k: int | None = None,
) -> list[tuple[DocumentChunk, float]]:
    """
    Return chunks for *doc_id* ranked by cosine similarity to *query_vector*.

    Zero-norm guard is baked into cosine_similarity; chunks scoring 0 are still
    returned but rank last so the caller can distinguish them from empty results.
    """
    top_k = top_k or settings.retrieval_top_k
    async with AsyncSession(engine) as sess:
        chunks = await get_chunks_for_doc(session=sess, doc_id=doc_id)
        scored: list[tuple[DocumentChunk, float]] = []
        for chunk in chunks:
            vec = _parse_embedding(chunk.embedding)
            if vec is None:
                continue
            score = cosine_similarity(query_vector, vec)
            scored.append((chunk, score))

    scored.sort(key=lambda item: (-item[1], item[0].page))
    return scored[:top_k]
