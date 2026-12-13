"""FastAPI routes for document generation and file downloads."""

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse

from backend.app.modules.documents.schemas.document_schema import (
    GenerateDocumentRequest,
    GenerateDocumentResponse,
)
from backend.app.modules.documents.service.document_service import get_document_service

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


@router.post("/generate", response_model=GenerateDocumentResponse)
async def generate_document(request: GenerateDocumentRequest) -> GenerateDocumentResponse:
    """Generate a deliverable document in the requested format."""
    try:
        return get_document_service().generate(request)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.get("/download/{filename}")
async def download_document(filename: str) -> FileResponse:
    """Download a previously generated deliverable by filename."""
    try:
        file_path = get_document_service().get_file_path(filename)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    return FileResponse(path=str(file_path), filename=file_path.name)
