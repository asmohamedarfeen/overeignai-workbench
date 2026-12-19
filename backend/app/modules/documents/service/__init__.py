"""Document module services."""

from app.modules.documents.service.document_service import (
    DocumentGeneratorService,
    get_document_service,
)

__all__ = [
    "DocumentGeneratorService",
    "get_document_service",
]
