"""Document generation module (DOCX, PPTX, XLSX, Markdown, JSON)."""

from app.modules.documents.api.routes import router
from app.modules.documents.schemas.document_schema import (
    DocumentFormat,
    DocumentSection,
    GenerateDocumentRequest,
    GenerateDocumentResponse,
)
from app.modules.documents.service.document_service import (
    DocumentGeneratorService,
    get_document_service,
)

__all__ = [
    "router",
    "DocumentFormat",
    "DocumentSection",
    "GenerateDocumentRequest",
    "GenerateDocumentResponse",
    "DocumentGeneratorService",
    "get_document_service",
]
