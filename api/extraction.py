"""
Typed structured extraction for uploaded documents.

Runs once per document after ingestion finishes. Produces a concise lesson summary,
key topics, estimated difficulty, and concept list that can be surfaced to the
student in the UI later.

Uses low-temperature Ollama calls with the RESPONSE_SCHEMA-like strict-binding
pattern already established in tutor_resp.py.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from llm_factory import get_chat_llm


# ── Schemas ──────────────────────────────────────────────────────────────────


class ConceptEntry(BaseModel):
    name: str
    brief: str = Field(description="One-sentence plain-English description.")


class KeyTopics(BaseModel):
    topics: list[str] = Field(min_length=1, description="High-level topics covered.")
    concepts: list[ConceptEntry] = Field(
        min_length=1,
        description="Important sub-concepts or definitions worth remembering.",
    )


class LessonExtraction(BaseModel):
    summary: str = Field(description="2-4 sentences capturing what this document teaches.")
    difficulty: str = Field(
        description="One of: beginner, intermediate, advanced, mixed",
    )
    key_topics: KeyTopics


_EXTRACTION_SCHEMA: dict[str, Any] = LessonExtraction.model_json_schema()

_SYSTEM_PROMPT = """You are a teaching assistant reviewing a student's uploaded study material.
Produce a concise structured overview that will help the AI tutor ground future explanations.
Be factual — do not invent content not present in the provided text snippets.
Your output must match the requested JSON schema exactly."""


# ── Public API ───────────────────────────────────────────────────────────────


async def extract_document_summary(
    doc_name: str,
    first_pages_text: str,
) -> LessonExtraction:
    """
    Generate a LessonExtraction from the first N pages of document text.

    Parameters
    ----------
    doc_name : str
        Display name used in the prompt for attribution.
    first_pages_text : str
        Concatenated page texts (usually the first 3-5 pages); keep < 2000 tokens
        so the LLM call stays cheap.

    Returns
    -------
    LessonExtraction
        Parsed typed result. On parse failure falls back to a minimal safe object.
    """
    llm = get_chat_llm(temperature=0.1, num_predict=600)

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Document: {doc_name}\n\n"
                f"First few pages:\n{first_pages_text}\n\n"
                f"Return a LessonExtraction JSON matching this schema:"
            ),
        },
    ]

    try:
        resp = await llm.ainvoke(messages, config={"response_format": _EXTRACTION_SCHEMA})
        raw = resp.content if hasattr(resp, "content") else str(resp)
        return _parse_extraction(raw)
    except Exception as exc:
        print(f"⚠️ Structured extraction failed: {exc}")
        return _fallback(doc_name)


def _parse_extraction(raw: str) -> LessonExtraction:
    clean = raw.strip()
    if clean.startswith("```"):
        clean = re.sub(r"^```[a-z]*\s*\n?", "", clean)
        clean = re.sub(r"\n?```\s*$", "", clean)
    match = re.search(r"\{.*\}", clean, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in extraction output")
    obj = json.loads(match.group(0))
    # Normalise loose key names the way tutor_resp.normalize_keys does.
    normalise_keys(obj)
    return LessonExtraction.model_validate(obj)


def _fallback(doc_name: str) -> LessonExtraction:
    return LessonExtraction(
        summary=f"An overview of '{doc_name}' is being prepared.",
        difficulty="mixed",
        key_topics=KeyTopics(topics=["general"], concepts=[ConceptEntry(name="overview", brief="Use the full document context during tutoring.")]),
    )


_KEY_MAP = {
    "speech_response": "speakingresponse",
    "speech": "speakingresponse",
    "response": "speakingresponse",
    "board": "boardresponse",
    "board_response": "boardresponse",
    "board_data": "boardresponse",
}


def normalise_keys(d: dict) -> dict:
    for old, new in _KEY_MAP.items():
        if old in d and new not in d:
            d[new] = d.pop(old)
    for val in d.values():
        if isinstance(val, dict):
            normalise_keys(val)
    return d
