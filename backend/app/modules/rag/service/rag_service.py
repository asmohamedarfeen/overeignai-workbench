"""Local Hybrid RAG service combining FAISS dense search, BM25, and RRF."""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import docx
import faiss
import numpy as np
from pypdf import PdfReader
from rank_bm25 import BM25Okapi

from app.modules.rag.schemas.rag_schema import (
    IngestRequest,
    IngestResponse,
    SearchHit,
    SearchRequest,
    SearchResponse,
)
from app.modules.vision_ocr.service.embed_service import (
    EmbeddingService,
    get_embedding_service,
)

logger = logging.getLogger(__name__)

_TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")
_RRF_K = 60


@dataclass(frozen=True)
class _IndexedChunk:
    """Internal representation of a single indexed text chunk."""

    doc_id: str
    title: str
    source: str
    chunk_index: int
    content: str
    tokens: list[str]


def _tokenize(text: str) -> list[str]:
    """Tokenize text while preserving compound industrial tags like PV-104B."""
    lowered = text.lower()
    raw_tokens = _TOKEN_PATTERN.findall(lowered)
    tokens: list[str] = []
    for tok in raw_tokens:
        tokens.append(tok)
        if "-" in tok or "_" in tok:
            parts = [p for p in re.split(r"[-_]", tok) if p]
            if len(parts) > 1:
                tokens.extend(parts)
    return tokens


def _chunk_text(text: str, chunk_size: int = 800, chunk_overlap: int = 150) -> list[str]:
    """Split text into overlapping chunks, preferring natural boundaries."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    text_len = len(cleaned)

    while start < text_len:
        end = min(start + chunk_size, text_len)
        if end < text_len:
            window = cleaned[start:end]
            split_at = max(window.rfind("\n\n"), window.rfind(". "), window.rfind(" "))
            if split_at > chunk_size // 2:
                end = start + split_at + 1

        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)

        if end >= text_len:
            break
        next_start = end - chunk_overlap
        start = next_start if next_start > start else end

    return chunks


class HybridRAGService:
    """In-memory hybrid RAG engine using FAISS IndexFlatIP + BM25Okapi + RRF."""

    def __init__(
        self,
        embedding_service: EmbeddingService | None = None,
        chunk_size: int = 800,
        chunk_overlap: int = 150,
    ) -> None:
        self._embedding_service = embedding_service or get_embedding_service()
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap
        self._lock = asyncio.Lock()

        self._chunks: list[_IndexedChunk] = []
        self._documents: list[dict[str, Any]] = []
        self._index: faiss.IndexFlatIP | None = None
        self._dimension: int | None = None
        self._bm25: BM25Okapi | None = None

    async def ingest_text(self, req: IngestRequest) -> IngestResponse:
        """Chunk, embed, and index a text document into FAISS and BM25."""
        raw_chunks = _chunk_text(
            req.content,
            chunk_size=self._chunk_size,
            chunk_overlap=self._chunk_overlap,
        )
        if not raw_chunks:
            raise ValueError("Document content produced no indexable chunks")

        embed_response = await self._embed_texts(raw_chunks, input_type="document")
        if len(embed_response.embeddings) != len(raw_chunks):
            raise ValueError(
                "Embedding count mismatch: "
                f"expected {len(raw_chunks)}, got {len(embed_response.embeddings)}"
            )

        vectors = np.asarray(embed_response.embeddings, dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape[1] == 0:
            raise ValueError("Invalid embedding dimensions returned")
        faiss.normalize_L2(vectors)

        doc_id = str(uuid.uuid4())
        new_chunks = [
            _IndexedChunk(
                doc_id=doc_id,
                title=req.title,
                source=req.source,
                chunk_index=idx,
                content=chunk_text,
                tokens=_tokenize(chunk_text),
            )
            for idx, chunk_text in enumerate(raw_chunks)
        ]

        async with self._lock:
            dim = vectors.shape[1]
            if self._index is None:
                self._dimension = dim
                self._index = faiss.IndexFlatIP(dim)
            elif self._dimension != dim:
                raise ValueError(
                    f"Embedding dimension mismatch: expected {self._dimension}, got {dim}"
                )

            self._index.add(vectors)
            self._chunks.extend(new_chunks)
            self._rebuild_bm25()

            self._documents.append(
                {
                    "doc_id": doc_id,
                    "title": req.title,
                    "source": req.source,
                    "chunks_indexed": len(new_chunks),
                    "metadata": dict(req.metadata),
                    "created_at": datetime.now(UTC).isoformat(),
                }
            )

        logger.info("Indexed document %s (%d chunks)", doc_id, len(new_chunks))
        return IngestResponse(
            doc_id=doc_id,
            title=req.title,
            chunks_indexed=len(new_chunks),
        )

    async def ingest_file(
        self,
        file_path: str,
        title: str | None = None,
        source: str | None = None,
    ) -> IngestResponse:
        """Extract text from a local .txt, .md, .pdf, or .docx file and index it."""
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {file_path}")

        ext = path.suffix.lower()
        if ext in {".txt", ".md"}:
            content = path.read_text(encoding="utf-8")
        elif ext == ".pdf":
            reader = PdfReader(str(path))
            pages = [page.extract_text() or "" for page in reader.pages]
            content = "\n\n".join(p.strip() for p in pages if p.strip())
        elif ext == ".docx":
            document = docx.Document(str(path))
            paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
            content = "\n\n".join(paragraphs)
        else:
            raise ValueError(f"Unsupported file extension: {ext}")

        if not content.strip():
            raise ValueError(f"No extractable text found in file: {file_path}")

        cleaned_source = (source or "").strip()
        resolved_title = ((title or "").strip() or path.stem)[:300]
        resolved_source = (cleaned_source or str(path))[:500]
        display_filename = Path(cleaned_source).name if cleaned_source else path.name

        req = IngestRequest(
            title=resolved_title,
            content=content,
            source=resolved_source,
            metadata={"filename": display_filename, "extension": ext},
        )
        return await self.ingest_text(req)

    async def _embed_texts(
        self,
        texts: list[str],
        input_type: Literal["document", "query"],
    ) -> Any:
        """Call embedding service with input_type, compatible with legacy mocks without it."""
        try:
            return await self._embedding_service.embed(texts, input_type=input_type)
        except TypeError as exc:
            if "unexpected keyword argument 'input_type'" not in str(exc):
                raise
            return await self._embedding_service.embed(texts)

    async def search(self, req: SearchRequest) -> SearchResponse:
        """Run hybrid FAISS + BM25 search fused with Reciprocal Rank Fusion."""
        if not self._chunks or self._index is None:
            return SearchResponse(query=req.query, hits=[])

        embed_response = await self._embed_texts([req.query], input_type="query")
        if not embed_response.embeddings:
            return SearchResponse(query=req.query, hits=[])

        query_vec = np.asarray(embed_response.embeddings, dtype=np.float32)
        faiss.normalize_L2(query_vec)

        async with self._lock:
            total_chunks = len(self._chunks)
            if total_chunks == 0 or self._index is None:
                return SearchResponse(query=req.query, hits=[])

            candidate_k = min(total_chunks, max(req.top_k * 3, 15))
            _, dense_indices = self._index.search(query_vec, candidate_k)
            dense_ranked = [int(idx) for idx in dense_indices[0] if 0 <= idx < total_chunks]

            bm25_ranked = self._bm25_rank(req.query, candidate_k)
            fused = self._reciprocal_rank_fusion(dense_ranked, bm25_ranked)

            hits: list[SearchHit] = []
            for chunk_idx, rrf_score in fused[: req.top_k]:
                chunk = self._chunks[chunk_idx]
                hits.append(
                    SearchHit(
                        doc_id=chunk.doc_id,
                        title=chunk.title,
                        source=chunk.source,
                        chunk_index=chunk.chunk_index,
                        content=chunk.content,
                        score=round(rrf_score, 6),
                    )
                )

        return SearchResponse(query=req.query, hits=hits)

    def list_documents(self) -> list[dict[str, Any]]:
        """Return metadata summaries for all indexed documents."""
        return [dict(doc) for doc in self._documents]

    def _rebuild_bm25(self) -> None:
        """Rebuild the BM25Okapi index from current chunks."""
        corpus = [chunk.tokens for chunk in self._chunks]
        if not corpus:
            self._bm25 = None
            return
        self._bm25 = BM25Okapi(corpus)

    def _bm25_rank(self, query: str, limit: int) -> list[int]:
        """Rank chunk indices lexically, handling single-doc and small-corpus edge cases."""
        query_tokens = _tokenize(query)
        if not query_tokens or not self._chunks:
            return []

        query_token_set = set(query_tokens)
        if len(self._chunks) == 1:
            overlap = len(query_token_set.intersection(self._chunks[0].tokens))
            return [0] if overlap > 0 else []

        if self._bm25 is None:
            return []

        scores = self._bm25.get_scores(query_tokens)
        ranked_indices = [
            idx
            for idx in np.argsort(scores)[::-1]
            if scores[idx] > 0 or query_token_set.intersection(self._chunks[idx].tokens)
        ]
        return [int(idx) for idx in ranked_indices[:limit]]

    @staticmethod
    def _reciprocal_rank_fusion(
        dense_ranked: list[int],
        bm25_ranked: list[int],
        k: int = _RRF_K,
    ) -> list[tuple[int, float]]:
        """Combine dense and lexical rankings via Reciprocal Rank Fusion."""
        rrf_scores: dict[int, float] = {}
        for rank, idx in enumerate(dense_ranked, start=1):
            rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (k + rank)
        for rank, idx in enumerate(bm25_ranked, start=1):
            rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (k + rank)

        return sorted(rrf_scores.items(), key=lambda item: item[1], reverse=True)


@lru_cache(maxsize=1)
def get_rag_service() -> HybridRAGService:
    """Return a singleton HybridRAGService instance."""
    return HybridRAGService()
