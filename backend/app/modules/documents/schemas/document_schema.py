"""Pydantic schemas for document generation requests and responses."""

from typing import Literal

from pydantic import BaseModel, Field

DocumentFormat = Literal["docx", "pptx", "xlsx", "md", "json"]


class DocumentSection(BaseModel):
    """A single structured section within a generated document."""

    heading: str = Field(min_length=1, description="Section heading text.")
    body: str = Field(default="", description="Main narrative paragraph(s) for the section.")
    bullets: list[str] = Field(
        default_factory=list,
        description="Optional bullet points for the section.",
    )
    table: list[list[str]] = Field(
        default_factory=list,
        description="Optional 2D table of string cells (first row treated as headers).",
    )


class GenerateDocumentRequest(BaseModel):
    """Request payload for generating a deliverable document."""

    title: str = Field(min_length=1, description="Document title.")
    format: DocumentFormat = Field(description="Target output format.")
    sections: list[DocumentSection] = Field(
        default_factory=list,
        description="Ordered list of document sections.",
    )
    filename: str | None = Field(
        default=None,
        description="Optional desired filename (sanitized before saving).",
    )


class GenerateDocumentResponse(BaseModel):
    """Response metadata for a generated deliverable document."""

    filename: str = Field(description="Sanitized output filename.")
    format: DocumentFormat = Field(description="Generated document format.")
    file_path: str = Field(description="Resolved path to the generated file.")
    size_bytes: int = Field(ge=0, description="File size in bytes.")
