"""Pydantic request and response schemas for Hybrid RAG."""

from __future__ import annotations

from pydantic import BaseModel, Field


class IngestRequest(BaseModel):
    """Request payload for ingesting text into the local RAG index."""

    title: str = Field(..., min_length=1, max_length=300)
    content: str = Field(..., min_length=1)
    source: str = Field(default="manual", max_length=500)
    metadata: dict[str, str] = Field(default_factory=dict)


class IngestResponse(BaseModel):
    """Response returned after indexing a document."""

    doc_id: str
    title: str
    chunks_indexed: int


class SearchRequest(BaseModel):
    """Request payload for hybrid dense + lexical search."""

    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)


class SearchHit(BaseModel):
    """A single ranked chunk returned from hybrid search."""

    doc_id: str
    title: str
    source: str
    chunk_index: int
    content: str
    score: float


class SearchResponse(BaseModel):
    """Response containing ranked search hits for a query."""

    query: str
    hits: list[SearchHit]
