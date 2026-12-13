"""Tests for DocumentGeneratorService and document generation API endpoints."""

from __future__ import annotations

import json
from pathlib import Path

import docx
import openpyxl
import pptx
import pytest
from app.modules.documents.schemas.document_schema import (
    DocumentSection,
    GenerateDocumentRequest,
)
from app.modules.documents.service.document_service import DocumentGeneratorService
from fastapi.testclient import TestClient


def test_document_generator_creates_valid_office_and_text_files(tmp_path: Path) -> None:
    """DocumentGeneratorService produces valid non-empty .docx, .pptx, .xlsx, .md, and .json."""
    service = DocumentGeneratorService(output_dir=tmp_path)

    sections = [
        DocumentSection(
            heading="Executive Summary",
            body="Valve PV-104B passed inspection under SOP-42.",
            bullets=["Zero external egress", "All checks verified"],
            table=[
                ["Asset", "Status", "Pressure_PSI"],
                ["PV-104B", "PASS", "150"],
            ],
        )
    ]

    # .docx
    docx_res = service.generate(
        GenerateDocumentRequest(
            filename="report.docx",
            format="docx",
            title="SovereignAI Inspection Report",
            sections=sections,
        )
    )
    docx_path = Path(docx_res.file_path)
    assert docx_path.exists() and docx_path.stat().st_size > 0
    loaded_docx = docx.Document(str(docx_path))
    full_docx_text = "\n".join(p.text for p in loaded_docx.paragraphs)
    assert "SovereignAI Inspection Report" in full_docx_text

    # .pptx
    pptx_res = service.generate(
        GenerateDocumentRequest(
            filename="deck.pptx",
            format="pptx",
            title="SovereignAI Briefing",
            sections=sections,
        )
    )
    pptx_path = Path(pptx_res.file_path)
    assert pptx_path.exists() and pptx_path.stat().st_size > 0
    loaded_pptx = pptx.Presentation(str(pptx_path))
    assert len(loaded_pptx.slides) >= 1

    # .xlsx
    xlsx_res = service.generate(
        GenerateDocumentRequest(
            filename="metrics.xlsx",
            format="xlsx",
            title="Metrics Workbook",
            sections=sections,
        )
    )
    xlsx_path = Path(xlsx_res.file_path)
    assert xlsx_path.exists() and xlsx_path.stat().st_size > 0
    loaded_wb = openpyxl.load_workbook(str(xlsx_path))
    assert len(loaded_wb.sheetnames) >= 1

    # .md
    md_res = service.generate(
        GenerateDocumentRequest(
            filename="summary.md",
            format="md",
            title="Markdown Summary",
            sections=sections,
        )
    )
    md_path = Path(md_res.file_path)
    assert md_path.exists() and md_path.stat().st_size > 0
    assert "Markdown Summary" in md_path.read_text(encoding="utf-8")

    # .json
    json_res = service.generate(
        GenerateDocumentRequest(
            filename="payload.json",
            format="json",
            title="JSON Export",
            sections=sections,
        )
    )
    json_path = Path(json_res.file_path)
    assert json_path.exists() and json_path.stat().st_size > 0
    parsed = json.loads(json_path.read_text(encoding="utf-8"))
    assert parsed["title"] == "JSON Export"


@pytest.mark.parametrize(
    "bad_filename",
    [
        "../escape.docx",
        "../../etc/passwd.json",
        "/tmp/absolute.md",
        "sub/dir/nested.xlsx",
        "..",
    ],
)
def test_document_generator_rejects_path_traversal(tmp_path: Path, bad_filename: str) -> None:
    """DocumentGeneratorService.get_file_path rejects filenames attempting path traversal."""
    service = DocumentGeneratorService(output_dir=tmp_path)
    with pytest.raises(ValueError):
        service.get_file_path(bad_filename)


def test_documents_generate_endpoint(client: TestClient, tmp_path: Path) -> None:
    """POST /api/v1/documents/generate creates a file and returns metadata."""
    from app.modules.documents.service.document_service import get_document_service

    service = get_document_service()
    original_dir = service.output_dir
    service.output_dir = tmp_path
    try:
        response = client.post(
            "/api/v1/documents/generate",
            json={
                "filename": "api_report.md",
                "format": "md",
                "title": "API Generated Report",
                "sections": [{"heading": "Overview", "body": "Generated locally."}],
            },
        )
    finally:
        service.output_dir = original_dir

    assert response.status_code == 200
    payload = response.json()
    assert payload["format"] == "md"
    assert payload["size_bytes"] > 0
    assert Path(payload["file_path"]).name == "api_report.md"
