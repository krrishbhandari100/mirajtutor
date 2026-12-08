"""
PDF page → text chunks for embedding.

Uses LangChain's RecursiveCharacterTextSplitter with defaults of ~800 chars
and 120-char overlap. Skips pages whose extracted text is empty after stripping.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter
from config import settings


@dataclass
class Chunk:
    """A single text chunk ready for embedding + storage."""

    chunk_id: str
    doc_id: str
    doc_name: str
    page: int
    text: str


def make_chunker() -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        length_function=len,
        separators=["\n\n", "\n", " ", ""],
    )


def chunk_pdf(parsed: dict, doc_id: str | None = None) -> list[Chunk]:
    """
    Convert the output of document_parser.parse_pdf into a flat list of Chunk objects.

    Parameters
    ----------
    parsed : dict
        Output of parse_document — must contain ``type`` == 'pdf', a list of
        page dicts (each with ``number`` and ``text``), and optional metadata.
    doc_id : str | None, optional
        Document UUID from _make_storage_context(). If None, generates a new UUID.
        This preserves document identity across the RAG pipeline (upload → chunk → store).

    Returns
    -------
    list[Chunk]
        Ordered by page then chunk index within the page. Empty pages are skipped.
    """
    if parsed.get("type") != "pdf":
        return []

    doc_id = doc_id or str(uuid.uuid4())
    doc_name = parsed.get("filename", "document")
    splitter = make_chunker()
    chunks: list[Chunk] = []

    for page_info in parsed.get("pages", []):
        page_number = page_info.get("number")
        raw_text = (page_info.get("text") or "").strip()
        if not raw_text:
            continue  # skip blank pages

        sub_chunks = splitter.split_text(raw_text)
        for idx, text in enumerate(sub_chunks):
            text = text.strip()
            if not text:
                continue
            chunks.append(Chunk(
                chunk_id=str(uuid.uuid4()),
                doc_id=doc_id,
                doc_name=doc_name,
                page=page_number,
                text=text,
            ))

    return chunks
