import type {
  AgentMode,
  HealthResponse,
  ModelInfo,
  RouteDecision,
  RouteRequest,
  SessionDetail,
  SessionInfo,
  StepEvent,
  TaskRequest,
  TaskResult,
} from "../types/api";
import { openEventStream, requestJson } from "./apiClient";

export interface StreamTaskOptions {
  signal?: AbortSignal;
  onEvent: (event: StepEvent) => void;
}

function parseSseBlock(rawBlock: string): StepEvent | null {
  const lines = rawBlock.split(/\r?\n/);
  let eventName = "message";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) {
      continue;
    }
    if (line.startsWith("event:")) {
      eventName = line.slice("event:".length).trim() || "message";
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice("data:".length).trimStart());
    }
  }

  if (dataLines.length === 0) {
    return null;
  }

  const rawData = dataLines.join("\n");
  try {
    const parsed = JSON.parse(rawData) as unknown;
    const data =
      parsed !== null && typeof parsed === "object" && !Array.isArray(parsed)
        ? (parsed as Record<string, unknown>)
        : { value: parsed };
    return { event: eventName, data };
  } catch {
    return { event: eventName, data: { raw: rawData } };
  }
}

/** Execute a multi-step local agent task and return the final result. */
export function runTask(request: TaskRequest): Promise<TaskResult> {
  return requestJson<TaskResult>("/api/v1/tasks/run", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

/** Stream StateLoop execution events via POST /api/v1/tasks/stream SSE. */
export async function streamTask(
  request: TaskRequest,
  options: StreamTaskOptions,
): Promise<void> {
  const response = await openEventStream("/api/v1/tasks/stream", request, options.signal);
  if (!response.body) {
    throw new Error("Streaming response body is unavailable.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }

      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() ?? "";

      for (const block of blocks) {
        const parsed = parseSseBlock(block);
        if (parsed) {
          options.onEvent(parsed);
        }
      }
    }

    buffer += decoder.decode();
    if (buffer.trim()) {
      const trailing = parseSseBlock(buffer);
      if (trailing) {
        options.onEvent(trailing);
      }
    }
  } finally {
    reader.releaseLock();
  }
}

/** Select the optimal local model for a prompt and optional task hint. */
export function selectModel(request: RouteRequest): Promise<RouteDecision> {
  return requestJson<RouteDecision>("/api/v1/router/select", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

/** List all local models registered in the SovereignAI model registry. */
export function listModels(): Promise<ModelInfo[]> {
  return requestJson<ModelInfo[]>("/api/v1/router/models", {
    method: "GET",
  });
}

/** Fetch backend health, settings summary, and sovereignty telemetry. */
export function getHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health", {
    method: "GET",
  });
}

/** List persisted agent sessions from the backend. */
export function listSessions(): Promise<SessionInfo[]> {
  return requestJson<SessionInfo[]>("/api/v1/sessions", {
    method: "GET",
  });
}

/** Create a new persisted agent session on the backend. */
export function createSession(
  title?: string,
  mode?: AgentMode,
): Promise<SessionInfo> {
  return requestJson<SessionInfo>("/api/v1/sessions", {
    method: "POST",
    body: JSON.stringify({
      ...(title ? { title } : {}),
      ...(mode ? { mode } : {}),
    }),
  });
}

/** Fetch full session details and message history by session ID. */
export function getSession(sessionId: string): Promise<SessionDetail> {
  return requestJson<SessionDetail>(`/api/v1/sessions/${encodeURIComponent(sessionId)}`, {
    method: "GET",
  });
}

/** Delete a persisted session by session ID. */
export function deleteSession(sessionId: string): Promise<void> {
  return requestJson<void>(`/api/v1/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
  });
}
