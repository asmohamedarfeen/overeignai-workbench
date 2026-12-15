const RAW_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

/** Normalized API base URL (empty string in dev so Vite proxy handles /api and /health). */
export const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, "");

/** Structured error thrown when a backend request fails. */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string, message?: string) {
    super(message ?? detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

/** Build a full request URL from a relative API path. */
export function buildApiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  let detail = response.statusText || `HTTP ${response.status}`;
  try {
    const contentType = response.headers.get("content-type") ?? "";
    if (contentType.includes("application/json")) {
      const payload = (await response.json()) as { detail?: unknown; message?: unknown };
      if (typeof payload.detail === "string" && payload.detail.trim()) {
        detail = payload.detail;
      } else if (typeof payload.message === "string" && payload.message.trim()) {
        detail = payload.message;
      } else {
        detail = JSON.stringify(payload);
      }
    } else {
      const text = await response.text();
      if (text.trim()) {
        detail = text;
      }
    }
  } catch {
    // Keep fallback statusText when error body cannot be parsed.
  }
  return new ApiError(response.status, detail);
}

/** Execute a JSON HTTP request against the local FastAPI backend. */
export async function requestJson<TResponse>(
  path: string,
  options: RequestInit = {},
): Promise<TResponse> {
  const headers = new Headers(options.headers);
  if (options.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }

  const response = await fetch(buildApiUrl(path), {
    ...options,
    headers,
  });

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  return (await response.json()) as TResponse;
}

/** Execute a multipart/form-data HTTP request against the local FastAPI backend. */
export async function requestFormData<TResponse>(
  path: string,
  formData: FormData,
  options: Omit<RequestInit, "body"> = {},
): Promise<TResponse> {
  const headers = new Headers(options.headers);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }

  const response = await fetch(buildApiUrl(path), {
    ...options,
    method: options.method ?? "POST",
    body: formData,
    headers,
  });

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  return (await response.json()) as TResponse;
}

/** Open a streaming POST request (used for SSE endpoints). */
export async function openEventStream(
  path: string,
  body: unknown,
  signal?: AbortSignal,
): Promise<Response> {
  const response = await fetch(buildApiUrl(path), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(body),
    signal,
  });

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  return response;
}
