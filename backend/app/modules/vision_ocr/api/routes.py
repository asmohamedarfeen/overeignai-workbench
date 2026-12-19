"""HTTP endpoints for OCR text extraction and local embeddings."""

from __future__ import annotations

from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from app.modules.vision_ocr.schemas.ocr_schema import (
    EmbedRequest,
    EmbedResponse,
    OCRResponse,
    VisionAnalyzeResponse,
)
from app.modules.vision_ocr.service.embed_service import (
    EmbeddingService,
    get_embedding_service,
)
from app.modules.vision_ocr.service.ocr_service import (
    OCRService,
    get_ocr_service,
)
from app.modules.vision_ocr.service.vision_service import (
    VisionService,
    get_vision_service,
)

router = APIRouter(prefix="/api/v1/ocr", tags=["vision_ocr"])


@router.post("/extract", response_model=OCRResponse)
async def extract_text(
    file: Annotated[UploadFile, File(...)],
    ocr_service: Annotated[OCRService, Depends(get_ocr_service)],
) -> OCRResponse:
    """Extract text blocks from an uploaded image using local PaddleOCR."""
    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )

    filename = file.filename or "upload.png"
    try:
        return await run_in_threadpool(ocr_service.extract_from_bytes, data, filename=filename)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="OCR extraction failed",
        ) from exc


@router.post("/embed", response_model=EmbedResponse)
async def generate_embeddings(
    payload: EmbedRequest,
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
) -> EmbedResponse:
    """Generate vector embeddings locally via Ollama."""
    try:
        return await embedding_service.embed(payload.texts, model=payload.model)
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


@router.post("/analyze", response_model=VisionAnalyzeResponse)
async def analyze_image(
    file: Annotated[UploadFile, File(...)],
    vision_service: Annotated[VisionService, Depends(get_vision_service)],
    prompt: Annotated[str, Form()] = "Analyze this image and extract key information.",
    model: Annotated[str | None, Form()] = None,
) -> VisionAnalyzeResponse:
    """Analyze an uploaded image with a prompt using local qwen3.5:9b via Ollama."""
    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )

    filename = file.filename or "upload.png"
    selected_model = (model.strip() or None) if model else None
    try:
        return await vision_service.analyze_image(
            image_bytes=data,
            prompt=prompt,
            filename=filename,
            content_type=file.content_type,
            model=selected_model,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Local vision service unavailable",
        ) from exc
