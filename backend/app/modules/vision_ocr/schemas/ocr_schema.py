"""Schemas for OCR extraction and local embedding endpoints."""

from pydantic import BaseModel, Field


class OCRTextBlock(BaseModel):
    """Single recognized text block with its confidence score."""

    text: str
    confidence: float = Field(ge=0.0, le=1.0)


class OCRResponse(BaseModel):
    """Structured response returned by OCR extraction."""

    text: str
    blocks: list[OCRTextBlock]
    engine: str = "paddleocr"


class EmbedRequest(BaseModel):
    """Request payload for generating local text embeddings."""

    texts: list[str]
    model: str = "nomic-embed-text"


class EmbedResponse(BaseModel):
    """Response payload containing generated embedding vectors."""

    model: str
    dimensions: int
    embeddings: list[list[float]]


class VisionAnalyzeResponse(BaseModel):
    """Response payload returned by local vision-language image analysis."""

    model: str
    analysis: str
    image_filename: str
