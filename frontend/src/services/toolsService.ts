import type {
  GenerateDocumentRequest,
  GenerateDocumentResponse,
  OCRResponse,
  SandboxExecRequest,
  SandboxExecResult,
  VisionAnalyzeResponse,
} from "../types/api";
import { buildApiUrl, requestFormData, requestJson } from "./apiClient";

/** Execute Python or Bash code inside an isolated Docker --network=none container. */
export function executeSandbox(request: SandboxExecRequest): Promise<SandboxExecResult> {
  return requestJson<SandboxExecResult>("/api/v1/sandbox/execute", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

/** Generate a deliverable document (DOCX, PPTX, XLSX, MD, JSON). */
export function generateDocument(
  request: GenerateDocumentRequest,
): Promise<GenerateDocumentResponse> {
  return requestJson<GenerateDocumentResponse>("/api/v1/documents/generate", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

/** Return the download URL for a generated deliverable document. */
export function getDownloadUrl(filename: string): string {
  return buildApiUrl(`/api/v1/documents/download/${encodeURIComponent(filename)}`);
}

/** Extract text blocks from an uploaded image using local PaddleOCR. */
export function extractOcr(file: File | Blob, filename?: string): Promise<OCRResponse> {
  const formData = new FormData();
  const resolvedName = filename ?? (file instanceof File ? file.name : "upload.png");
  formData.append("file", file, resolvedName);
  return requestFormData<OCRResponse>("/api/v1/ocr/extract", formData);
}

/** Analyze an uploaded image with a prompt using local qwen3.5:9b via Ollama. */
export function analyzeVision(
  file: File | Blob,
  prompt = "Analyze this image and extract key information.",
  filename?: string,
): Promise<VisionAnalyzeResponse> {
  const formData = new FormData();
  const resolvedName = filename ?? (file instanceof File ? file.name : "upload.png");
  formData.append("file", file, resolvedName);
  formData.append("prompt", prompt);
  return requestFormData<VisionAnalyzeResponse>("/api/v1/ocr/analyze", formData);
}
