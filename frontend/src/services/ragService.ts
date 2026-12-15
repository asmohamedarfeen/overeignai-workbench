import type {
  IngestRequest,
  IngestResponse,
  RagDocumentMetadata,
  SearchRequest,
  SearchResponse,
} from "../types/api";
import { requestFormData, requestJson } from "./apiClient";

/** Ingest text into the local FAISS + BM25 hybrid index. */
export function ingest(request: IngestRequest): Promise<IngestResponse> {
  return requestJson<IngestResponse>("/api/v1/rag/ingest", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

/** Upload and ingest a document file into the local FAISS + BM25 hybrid index. */
export function ingestFile(file: File): Promise<IngestResponse> {
  const formData = new FormData();
  formData.append("file", file);
  return requestFormData<IngestResponse>("/api/v1/rag/ingest-file", formData);
}

/** Execute hybrid dense + BM25 search with Reciprocal Rank Fusion. */
export function search(request: SearchRequest): Promise<SearchResponse> {
  return requestJson<SearchResponse>("/api/v1/rag/search", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

/** List metadata for all documents indexed in the local RAG store. */
export function listDocuments(): Promise<RagDocumentMetadata[]> {
  return requestJson<RagDocumentMetadata[]>("/api/v1/rag/documents", {
    method: "GET",
  });
}
