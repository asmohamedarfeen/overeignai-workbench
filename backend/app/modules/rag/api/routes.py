"""HTTP endpoints for local Hybrid RAG ingestion and search."""

from __future__ import annotations

from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.rag.schemas.rag_schema import (
    IngestRequest,
    IngestResponse,
    SearchRequest,
    SearchResponse,
)
from app.modules.rag.service.rag_service import HybridRAGService, get_rag_service

router = APIRouter(prefix="/api/v1/rag", tags=["rag"])


@router.post("/ingest", response_model=IngestResponse)
async def ingest_document(
    request: IngestRequest,
    rag_service: Annotated[HybridRAGService, Depends(get_rag_service)],
) -> IngestResponse:
    """Ingest text into the local FAISS + BM25 hybrid index."""
    try:
        return await rag_service.ingest_text(request)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Local embedding service unavailable",
        ) from exc


@router.post("/search", response_model=SearchResponse)
async def search_documents(
    request: SearchRequest,
    rag_service: Annotated[HybridRAGService, Depends(get_rag_service)],
) -> SearchResponse:
    """Execute hybrid dense + BM25 search with Reciprocal Rank Fusion."""
    try:
        return await rag_service.search(request)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Local embedding service unavailable",
        ) from exc


@router.get("/documents")
async def list_documents(
    rag_service: Annotated[HybridRAGService, Depends(get_rag_service)],
) -> list[dict[str, Any]]:
    """List metadata for all documents indexed in the local RAG store."""
    return rag_service.list_documents()
