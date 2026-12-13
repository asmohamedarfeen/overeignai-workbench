"""Document generation service for DOCX, PPTX, XLSX, Markdown, and JSON."""

import json
import re
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from backend.app.modules.documents.schemas.document_schema import (
    DocumentFormat,
    DocumentSection,
    GenerateDocumentRequest,
    GenerateDocumentResponse,
)

_DEFAULT_OUTPUT_DIR = Path("data/deliverables")
_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_INVALID_EXCEL_CHARS_RE = re.compile(r"[\\/*?:\[\]]+")


def _normalize_table(table: list[list[str]]) -> list[list[str]]:
    """Pad uneven table rows to a uniform column count."""
    if not table:
        return []
    max_cols = max((len(row) for row in table), default=0)
    if max_cols == 0:
        return []
    return [list(row) + [""] * (max_cols - len(row)) for row in table]


def _make_sheet_title(raw: str, existing: set[str]) -> str:
    """Create a valid, unique Excel worksheet title (max 31 chars)."""
    cleaned = _INVALID_EXCEL_CHARS_RE.sub("_", raw).strip() or "Sheet"
    base = cleaned[:31]
    candidate = base
    counter = 2
    while candidate in existing:
        suffix = f"_{counter}"
        candidate = f"{base[: 31 - len(suffix)]}{suffix}"
        counter += 1
    existing.add(candidate)
    return candidate


class DocumentGeneratorService:
    """Generates structured deliverable files under a sandboxed output directory."""

    def __init__(self, output_dir: Path | str = _DEFAULT_OUTPUT_DIR) -> None:
        self.output_dir = Path(output_dir).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def sanitize_filename(
        self,
        filename: str | None,
        title: str,
        fmt: DocumentFormat,
    ) -> str:
        """Build a safe filename with the target extension, preventing path traversal."""
        if filename is not None and filename.strip():
            raw_name = Path(filename.strip()).name
            cleaned = _UNSAFE_FILENAME_RE.sub("_", raw_name).strip("._")
            if not cleaned:
                raise ValueError("Invalid filename provided.")
        else:
            slug = _SLUG_RE.sub("-", title.lower()).strip("-") or "document"
            cleaned = f"{slug[:60]}_{uuid4().hex[:8]}"

        expected_ext = f".{fmt}"
        if not cleaned.lower().endswith(expected_ext):
            cleaned = f"{cleaned}{expected_ext}"
        return cleaned

    def get_file_path(self, filename: str) -> Path:
        """Resolve a filename inside output_dir, rejecting any path traversal."""
        if (
            not filename
            or "\x00" in filename
            or "/" in filename
            or "\\" in filename
            or filename in {".", ".."}
        ):
            raise ValueError("Invalid filename: path traversal is not allowed.")

        candidate = (self.output_dir / filename).resolve()
        if candidate.parent != self.output_dir or not candidate.is_relative_to(self.output_dir):
            raise ValueError("Invalid filename: resolved path escapes output directory.")
        return candidate

    def generate(self, request: GenerateDocumentRequest) -> GenerateDocumentResponse:
        """Generate a document in the requested format and return file metadata."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        safe_name = self.sanitize_filename(request.filename, request.title, request.format)
        target_path = self.get_file_path(safe_name)

        generators = {
            "docx": self._generate_docx,
            "pptx": self._generate_pptx,
            "xlsx": self._generate_xlsx,
            "md": self._generate_md,
            "json": self._generate_json,
        }
        generators[request.format](request, target_path)

        size_bytes = target_path.stat().st_size
        return GenerateDocumentResponse(
            filename=safe_name,
            format=request.format,
            file_path=str(target_path),
            size_bytes=size_bytes,
        )

    def _generate_docx(self, request: GenerateDocumentRequest, path: Path) -> None:
        """Write a Word document using python-docx."""
        try:
            from docx import Document
        except ImportError as exc:
            raise RuntimeError("python-docx is required to generate docx files.") from exc

        doc = Document()
        doc.add_heading(request.title, level=0)

        for section in request.sections:
            doc.add_heading(section.heading, level=1)
            if section.body:
                for paragraph in section.body.splitlines():
                    if paragraph.strip():
                        doc.add_paragraph(paragraph)
            for bullet in section.bullets:
                doc.add_paragraph(bullet, style="List Bullet")

            normalized_table = _normalize_table(section.table)
            if normalized_table:
                table = doc.add_table(
                    rows=len(normalized_table),
                    cols=len(normalized_table[0]),
                )
                table.style = "Table Grid"
                for row_idx, row_values in enumerate(normalized_table):
                    for col_idx, cell_value in enumerate(row_values):
                        table.cell(row_idx, col_idx).text = str(cell_value)

        doc.save(str(path))

    def _generate_pptx(self, request: GenerateDocumentRequest, path: Path) -> None:
        """Write a PowerPoint presentation using python-pptx."""
        try:
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError as exc:
            raise RuntimeError("python-pptx is required to generate pptx files.") from exc

        prs = Presentation()
        title_slide = prs.slides.add_slide(prs.slide_layouts[0])
        if title_slide.shapes.title is not None:
            title_slide.shapes.title.text = request.title
        if len(title_slide.placeholders) > 1:
            title_slide.placeholders[1].text = f"Sections: {len(request.sections)}"

        for section in request.sections:
            slide = prs.slides.add_slide(prs.slide_layouts[1])
            if slide.shapes.title is not None:
                slide.shapes.title.text = section.heading

            if len(slide.placeholders) > 1:
                text_frame = slide.placeholders[1].text_frame
                text_frame.clear()
                first_paragraph = True
                if section.body:
                    for line in section.body.splitlines():
                        if not line.strip():
                            continue
                        p = (
                            text_frame.paragraphs[0]
                            if first_paragraph
                            else text_frame.add_paragraph()
                        )
                        p.text = line
                        first_paragraph = False
                for bullet in section.bullets:
                    p = text_frame.paragraphs[0] if first_paragraph else text_frame.add_paragraph()
                    p.text = f"• {bullet}"
                    p.level = 0
                    first_paragraph = False

            normalized_table = _normalize_table(section.table)
            if normalized_table:
                rows = len(normalized_table)
                cols = len(normalized_table[0])
                table_shape = slide.shapes.add_table(
                    rows,
                    cols,
                    Inches(0.75),
                    Inches(4.2),
                    Inches(8.5),
                    Inches(2.5),
                )
                for row_idx, row_values in enumerate(normalized_table):
                    for col_idx, cell_value in enumerate(row_values):
                        table_shape.table.cell(row_idx, col_idx).text = str(cell_value)

        prs.save(str(path))

    def _generate_xlsx(self, request: GenerateDocumentRequest, path: Path) -> None:
        """Write an Excel workbook using openpyxl."""
        try:
            from openpyxl import Workbook
        except ImportError as exc:
            raise RuntimeError("openpyxl is required to generate xlsx files.") from exc

        wb = Workbook()
        overview = wb.active
        overview.title = "Overview"
        used_titles: set[str] = {"Overview"}

        overview.append(["Title", request.title])
        overview.append(["Section Count", len(request.sections)])
        overview.append([])
        overview.append(["Section", "Body", "Bullets"])

        for section in request.sections:
            overview.append(
                [
                    section.heading,
                    section.body,
                    "\n".join(section.bullets),
                ]
            )
            normalized_table = _normalize_table(section.table)
            if normalized_table:
                sheet_title = _make_sheet_title(section.heading, used_titles)
                ws = wb.create_sheet(title=sheet_title)
                for row in normalized_table:
                    ws.append(row)

        wb.save(str(path))

    def _generate_md(self, request: GenerateDocumentRequest, path: Path) -> None:
        """Write a clean Markdown document."""
        lines: list[str] = [f"# {request.title}", ""]

        for section in request.sections:
            lines.append(f"## {section.heading}")
            lines.append("")
            if section.body:
                lines.append(section.body.strip())
                lines.append("")
            if section.bullets:
                for bullet in section.bullets:
                    lines.append(f"- {bullet}")
                lines.append("")
            lines.extend(self._format_markdown_table(section))

        path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    @staticmethod
    def _format_markdown_table(section: DocumentSection) -> list[str]:
        """Format a section table as Markdown pipe-table lines."""
        normalized = _normalize_table(section.table)
        if not normalized:
            return []
        header = normalized[0]
        separator = ["---"] * len(header)
        table_lines = [
            "| " + " | ".join(cell.replace("|", "\\|") for cell in header) + " |",
            "| " + " | ".join(separator) + " |",
        ]
        for row in normalized[1:]:
            table_lines.append(
                "| " + " | ".join(cell.replace("|", "\\|") for cell in row) + " |"
            )
        table_lines.append("")
        return table_lines

    def _generate_json(self, request: GenerateDocumentRequest, path: Path) -> None:
        """Write a formatted JSON export of the document payload."""
        payload = {
            "title": request.title,
            "format": request.format,
            "sections": [section.model_dump() for section in request.sections],
        }
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


@lru_cache(maxsize=1)
def get_document_service() -> DocumentGeneratorService:
    """Return the cached DocumentGeneratorService singleton."""
    return DocumentGeneratorService()
