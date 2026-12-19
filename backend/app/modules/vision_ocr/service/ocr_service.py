"""Lazy-loaded PaddleOCR service supporting v2 and v3 result formats."""

from __future__ import annotations

import logging
import os
import tempfile
import threading
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.modules.vision_ocr.schemas.ocr_schema import OCRResponse, OCRTextBlock

logger = logging.getLogger(__name__)


def _parse_ocr_result(raw_result: Any) -> list[OCRTextBlock]:
    """Normalize PaddleOCR v2 and v3 output structures into OCRTextBlock items."""
    if not raw_result:
        return []

    blocks: list[OCRTextBlock] = []
    for entry in raw_result:
        if entry is None:
            continue

        # PaddleOCR v3 dict/object format: {"rec_texts": [...], "rec_scores": [...]}
        rec_texts = (
            entry.get("rec_texts") if isinstance(entry, dict) else getattr(entry, "rec_texts", None)
        )
        if rec_texts is not None:
            rec_scores = (
                entry.get("rec_scores")
                if isinstance(entry, dict)
                else getattr(entry, "rec_scores", None)
            ) or []
            for idx, text in enumerate(rec_texts):
                cleaned = str(text).strip()
                if not cleaned:
                    continue
                score = float(rec_scores[idx]) if idx < len(rec_scores) else 0.0
                blocks.append(OCRTextBlock(text=cleaned, confidence=_clamp_confidence(score)))
            continue

        # PaddleOCR v2 nested list format: [[box, (text, confidence)], ...]
        if isinstance(entry, (list, tuple)):
            for line in entry:
                if not isinstance(line, (list, tuple)) or len(line) < 2:
                    continue
                rec = line[1]
                if not isinstance(rec, (list, tuple)) or len(rec) < 2:
                    continue
                cleaned = str(rec[0]).strip()
                if not cleaned:
                    continue
                score = float(rec[1])
                blocks.append(OCRTextBlock(text=cleaned, confidence=_clamp_confidence(score)))

    return blocks


def _clamp_confidence(score: float) -> float:
    """Clamp confidence score into [0.0, 1.0]."""
    return max(0.0, min(1.0, score))


_EMPTY_OCR_MARKERS: frozenset[str] = frozenset(
    {
        "(no text detected)",
        "no text detected",
        "(no text detected in document by paddleocr)",
    }
)


def is_low_signal_ocr_text(
    text: str | None,
    blocks: Sequence[OCRTextBlock] | None = None,
) -> bool:
    """Return True when OCR output is empty, placeholder-only, or too noisy to answer a query."""
    stripped = (text or "").strip()
    if not stripped:
        return True
    if stripped.lower() in _EMPTY_OCR_MARKERS:
        return True
    alnum_count = sum(ch.isalnum() for ch in stripped)
    if alnum_count < 3:
        return True
    if blocks:
        avg_confidence = sum(block.confidence for block in blocks) / len(blocks)
        if avg_confidence < 0.35 and alnum_count < 15:
            return True
    return False


class OCRService:
    """Local OCR service wrapping PaddleOCR with lazy weight initialization."""

    def __init__(self, lang: str = "en", use_angle_cls: bool = True) -> None:
        self._lang = lang
        self._use_angle_cls = use_angle_cls
        self._engine: Any = None
        self._lock = threading.Lock()

    def _get_engine(self) -> Any:
        """Lazily import and instantiate PaddleOCR on first use."""
        if self._engine is None:
            with self._lock:
                if self._engine is None:
                    from paddleocr import PaddleOCR

                    logger.info(
                        "Initializing PaddleOCR engine (lang=%s, use_angle_cls=%s)",
                        self._lang,
                        self._use_angle_cls,
                    )
                    try:
                        # Disable oneDNN/MKL-DNN to avoid PaddlePaddle 3.x PIR attribute
                        # NotImplementedError on Windows CPU inference.
                        self._engine = PaddleOCR(
                            use_angle_cls=self._use_angle_cls,
                            lang=self._lang,
                            enable_mkldnn=False,
                        )
                    except TypeError:
                        self._engine = PaddleOCR(
                            use_angle_cls=self._use_angle_cls,
                            lang=self._lang,
                        )
        return self._engine

    def extract_from_path(self, file_path: str, filename: str | None = None) -> OCRResponse:
        """Run OCR on an image or document file at the given path."""
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"OCR input file not found: {file_path}")

        engine = self._get_engine()
        try:
            raw_result = engine.ocr(str(path), cls=self._use_angle_cls)
        except TypeError:
            # PaddleOCR v3+ removed the `cls` keyword from `.ocr()`
            raw_result = engine.ocr(str(path))

        blocks = _parse_ocr_result(raw_result)
        full_text = "\n".join(block.text for block in blocks)
        try:
            from app.modules.audit.service.audit_service import get_audit_service

            get_audit_service().record_event(
                action="ocr_extracted",
                module="vision_ocr",
                status="success",
                details={
                    "filename": filename or path.name,
                    "engine": "paddleocr",
                    "blocks_count": len(blocks),
                    "text_length": len(full_text),
                },
            )
        except Exception as exc:
            logger.debug("Skipped OCR audit event: %s", exc)
        return OCRResponse(text=full_text, blocks=blocks, engine="paddleocr")

    def extract_from_bytes(
        self,
        data: bytes,
        filename: str = "upload.png",
    ) -> OCRResponse:
        """Run OCR on raw image bytes by writing to a temporary file."""
        if not data:
            raise ValueError("Uploaded file is empty")

        suffix = Path(filename).suffix or ".png"
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp_file:
                tmp_file.write(data)
                tmp_path = tmp_file.name
            return self.extract_from_path(tmp_path, filename=filename)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.unlink(tmp_path)


@lru_cache(maxsize=1)
def get_ocr_service() -> OCRService:
    """Return a singleton OCRService instance."""
    return OCRService()
