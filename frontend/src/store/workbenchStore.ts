import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useReducer,
  type ReactNode,
} from "react";
import { getSovereignty } from "../services/auditService";
import {
  deleteSession,
  getHealth,
  getSession,
  listModels,
  listSessions,
} from "../services/workbenchService";
import type {
  AgentMode,
  ConversationThread,
  HealthResponse,
  IntentKind,
  ModelInfo,
  ModelSwitchedEventData,
  SessionInfo,
  SovereigntyStatus,
  StepEvent,
  TaskResult,
  ThreadMessage,
  ToolCallRecord,
} from "../types/api";

const DEFAULT_THREAD_TITLE = "New Session";
const WORKSPACE_STORAGE_KEY = "sovereign_thread_workspaces";

function loadWorkspaceMap(): Record<string, string> {
  try {
    const raw = window.localStorage.getItem(WORKSPACE_STORAGE_KEY);
    return raw ? (JSON.parse(raw) as Record<string, string>) : {};
  } catch {
    return {};
  }
}

function saveWorkspaceForSession(sessionId: string, path: string): void {
  try {
    const map = loadWorkspaceMap();
    if (path.trim()) {
      map[sessionId] = path.trim();
    } else {
      delete map[sessionId];
    }
    window.localStorage.setItem(WORKSPACE_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}

function generateThreadId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `thread-${crypto.randomUUID()}`;
  }
  return `thread-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function createEmptyThread(id = generateThreadId()): ConversationThread {
  return {
    id,
    title: DEFAULT_THREAD_TITLE,
    messages: [],
    updatedAt: new Date().toISOString(),
  };
}

function deriveThreadTitle(content: string): string {
  const normalized = content.trim().replace(/\s+/g, " ");
  if (!normalized) {
    return DEFAULT_THREAD_TITLE;
  }
  return normalized.length > 48 ? `${normalized.slice(0, 45)}...` : normalized;
}

export interface WorkbenchState {
  models: ModelInfo[];
  health: HealthResponse | null;
  sovereignty: SovereigntyStatus | null;
  activeTaskId: string | null;
  sessionId: string | null;
  activeModelId: string | null;
  activeIntent: IntentKind | null;
  activeMode: AgentMode | null;
  activeRationale: string | null;
  activeTaskType: string | null;
  activeProfile: string | null;
  modelsUsed: string[];
  modelSwitches: ModelSwitchedEventData[];
  isStreaming: boolean;
  events: StepEvent[];
  toolCalls: ToolCallRecord[];
  result: TaskResult | null;
  error: string | null;
  threads: ConversationThread[];
  activeThreadId: string;
}

const defaultThread = createEmptyThread("thread-default");

const initialState: WorkbenchState = {
  models: [],
  health: null,
  sovereignty: null,
  activeTaskId: null,
  sessionId: null,
  activeModelId: null,
  activeIntent: null,
  activeMode: null,
  activeRationale: null,
  activeTaskType: null,
  activeProfile: null,
  modelsUsed: [],
  modelSwitches: [],
  isStreaming: false,
  events: [],
  toolCalls: [],
  result: null,
  error: null,
  threads: [defaultThread],
  activeThreadId: defaultThread.id,
};

type ThreadMessagePatch = Partial<Omit<ThreadMessage, "id" | "role">>;

type WorkbenchAction =
  | { type: "SET_MODELS"; payload: ModelInfo[] }
  | { type: "SET_HEALTH"; payload: HealthResponse | null }
  | { type: "SET_SOVEREIGNTY"; payload: SovereigntyStatus | null }
  | { type: "STREAM_START" }
  | { type: "STREAM_EVENT"; payload: StepEvent }
  | { type: "STREAM_COMPLETE"; payload?: TaskResult | null }
  | { type: "STREAM_ERROR"; payload: string }
  | { type: "RESET_TASK" }
  | { type: "CREATE_THREAD"; payload: ConversationThread }
  | { type: "SELECT_THREAD"; payload: string }
  | { type: "SET_THREAD_SESSION_ID"; payload: { threadId: string; sessionId: string } }
  | { type: "SET_THREAD_WORKSPACE_PATH"; payload: { threadId: string; workspacePath: string } }
  | { type: "HYDRATE_SESSIONS"; payload: SessionInfo[] }
  | {
      type: "HYDRATE_THREAD_MESSAGES";
      payload: { threadId: string; messages: ThreadMessage[] };
    }
  | { type: "DELETE_THREAD"; payload: string }
  | { type: "APPEND_MESSAGE"; payload: { threadId: string; message: ThreadMessage } }
  | {
      type: "UPDATE_LAST_ASSISTANT_MESSAGE";
      payload: { threadId: string; patch: ThreadMessagePatch };
    };

function asString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function appendModelUsed(models: string[], modelId: string): string[] {
  const trimmed = modelId.trim();
  if (!trimmed || models[models.length - 1] === trimmed) {
    return models;
  }
  return [...models, trimmed];
}

function asRecord(value: unknown): Record<string, unknown> {
  if (value !== null && typeof value === "object" && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
  return {};
}

function asAgentMode(value: unknown): AgentMode | null {
  if (value === "auto" || value === "chat" || value === "build" || value === "plan") {
    return value;
  }
  return null;
}

function asIntentKind(value: unknown): IntentKind | null {
  if (value === "chat" || value === "agent") {
    return value;
  }
  return null;
}

function isTaskResult(value: unknown): value is TaskResult {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.task_id === "string" &&
    typeof candidate.status === "string" &&
    typeof candidate.final_output === "string" &&
    Array.isArray(candidate.tool_calls) &&
    Array.isArray(candidate.models_used)
  );
}

function upsertToolCall(
  toolCalls: ToolCallRecord[],
  incoming: ToolCallRecord,
): ToolCallRecord[] {
  const index = toolCalls.findIndex((item) => item.call_id === incoming.call_id);
  if (index === -1) {
    return [...toolCalls, incoming];
  }
  const next = [...toolCalls];
  next[index] = { ...next[index], ...incoming };
  return next;
}

function workbenchReducer(state: WorkbenchState, action: WorkbenchAction): WorkbenchState {
  switch (action.type) {
    case "SET_MODELS":
      return { ...state, models: action.payload };
    case "SET_HEALTH":
      return { ...state, health: action.payload };
    case "SET_SOVEREIGNTY":
      return { ...state, sovereignty: action.payload };
    case "STREAM_START":
      return {
        ...state,
        activeTaskId: null,
        activeModelId: null,
        activeIntent: null,
        activeMode: null,
        activeRationale: null,
        activeTaskType: null,
        activeProfile: null,
        modelsUsed: [],
        modelSwitches: [],
        isStreaming: true,
        events: [],
        toolCalls: [],
        result: null,
        error: null,
      };
    case "STREAM_EVENT": {
      const event = action.payload;
      const nextEvents = [...state.events, event];
      let nextTaskId = state.activeTaskId;
      let nextSessionId = state.sessionId;
      let nextModelId = state.activeModelId;
      let nextIntent = state.activeIntent;
      let nextMode = state.activeMode;
      let nextRationale = state.activeRationale;
      let nextTaskType = state.activeTaskType;
      let nextProfile = state.activeProfile;
      let nextModelsUsed = state.modelsUsed;
      let nextModelSwitches = state.modelSwitches;
      let nextToolCalls = state.toolCalls;
      let nextResult = state.result;
      let nextError = state.error;
      let nextStreaming = state.isStreaming;

      if (event.event === "session_started") {
        nextSessionId = asString(event.data.session_id) ?? nextSessionId;
        nextTaskId = asString(event.data.task_id) ?? nextTaskId;
        nextMode = asAgentMode(event.data.mode) ?? nextMode;
        nextIntent = asIntentKind(event.data.intent) ?? nextIntent;
        nextRationale = asString(event.data.rationale) ?? nextRationale;
        nextTaskType = asString(event.data.task_type) ?? nextTaskType;
        nextProfile = asString(event.data.profile) ?? nextProfile;
        const startedModel = asString(event.data.model_id);
        if (startedModel) {
          nextModelId = startedModel;
          nextModelsUsed = appendModelUsed(nextModelsUsed, startedModel);
        }
      } else if (event.event === "model_switched") {
        const prevModelId = state.activeModelId;
        const fromModel = asString(event.data.from_model);
        const toModel = asString(event.data.to_model);
        const reason = asString(event.data.reason) ?? "";
        const role = asString(event.data.role);
        if (fromModel && nextModelsUsed.length === 0) {
          nextModelsUsed = appendModelUsed(nextModelsUsed, fromModel);
        }
        if (toModel) {
          nextModelId = toModel;
          nextModelsUsed = appendModelUsed(nextModelsUsed, toModel);
        }
        if (fromModel || toModel) {
          nextModelSwitches = [
            ...nextModelSwitches,
            {
              from_model: fromModel ?? prevModelId ?? "",
              to_model: toModel ?? nextModelId ?? "",
              reason,
              ...(role ? { role } : {}),
            },
          ];
        }
      } else if (event.event === "tool_call") {
        const callId = asString(event.data.call_id);
        const toolName = asString(event.data.tool_name);
        if (callId && toolName) {
          const modelId = asString(event.data.model_id);
          const durationMs = asNumber(event.data.duration_ms);
          const phase = asString(event.data.phase);
          nextToolCalls = upsertToolCall(nextToolCalls, {
            call_id: callId,
            tool_name: toolName,
            args: asRecord(event.data.args),
            status: "running",
            output_summary: "",
            ...(modelId !== null ? { model_id: modelId } : {}),
            ...(durationMs !== null ? { duration_ms: durationMs } : {}),
            ...(phase !== null ? { phase } : {}),
          });
        }
      } else if (event.event === "tool_result") {
        const callId = asString(event.data.call_id);
        const toolName = asString(event.data.tool_name) ?? "tool";
        const status = asString(event.data.status) ?? "completed";
        const outputSummary = asString(event.data.output_summary) ?? "";
        if (callId) {
          const existing = nextToolCalls.find((t) => t.call_id === callId);
          const modelId = asString(event.data.model_id) ?? existing?.model_id;
          const durationMs = asNumber(event.data.duration_ms) ?? existing?.duration_ms;
          const phase = asString(event.data.phase) ?? existing?.phase;
          nextToolCalls = upsertToolCall(nextToolCalls, {
            call_id: callId,
            tool_name: existing?.tool_name ?? toolName,
            args: existing?.args ?? {},
            status,
            output_summary: outputSummary,
            ...(modelId !== undefined ? { model_id: modelId } : {}),
            ...(durationMs !== undefined ? { duration_ms: durationMs } : {}),
            ...(phase !== undefined ? { phase } : {}),
          });
        }
      } else if (event.event === "task_completed" && isTaskResult(event.data)) {
        nextResult = event.data;
        nextTaskId = event.data.task_id;
        nextSessionId = event.data.session_id || nextSessionId;
        nextToolCalls = event.data.tool_calls;
        nextMode = event.data.mode ?? nextMode;
        nextIntent = event.data.intent ?? nextIntent;
        if (event.data.models_used.length > 0) {
          nextModelsUsed = event.data.models_used;
          nextModelId = event.data.models_used[event.data.models_used.length - 1];
        }
      } else if (event.event === "task_error") {
        nextError = asString(event.data.error) ?? "Task execution failed.";
        nextStreaming = false;
      }

      return {
        ...state,
        activeTaskId: nextTaskId,
        sessionId: nextSessionId,
        activeModelId: nextModelId,
        activeIntent: nextIntent,
        activeMode: nextMode,
        activeRationale: nextRationale,
        activeTaskType: nextTaskType,
        activeProfile: nextProfile,
        modelsUsed: nextModelsUsed,
        modelSwitches: nextModelSwitches,
        isStreaming: nextStreaming,
        events: nextEvents,
        toolCalls: nextToolCalls,
        result: nextResult,
        error: nextError,
      };
    }
    case "STREAM_COMPLETE":
      return {
        ...state,
        isStreaming: false,
        result: action.payload ?? state.result,
      };
    case "STREAM_ERROR":
      return {
        ...state,
        isStreaming: false,
        error: action.payload,
      };
    case "RESET_TASK":
      return {
        ...state,
        activeTaskId: null,
        activeModelId: null,
        activeIntent: null,
        activeMode: null,
        activeRationale: null,
        activeTaskType: null,
        activeProfile: null,
        modelsUsed: [],
        modelSwitches: [],
        isStreaming: false,
        events: [],
        toolCalls: [],
        result: null,
        error: null,
      };
    case "CREATE_THREAD":
      return {
        ...state,
        threads: [action.payload, ...state.threads],
        activeThreadId: action.payload.id,
      };
    case "SELECT_THREAD": {
      const exists = state.threads.some((thread) => thread.id === action.payload);
      if (!exists) {
        return state;
      }
      return {
        ...state,
        activeThreadId: action.payload,
      };
    }
    case "SET_THREAD_SESSION_ID": {
      const { threadId, sessionId } = action.payload;
      const target = state.threads.find((t) => t.id === threadId);
      if (target?.workspacePath) {
        saveWorkspaceForSession(sessionId, target.workspacePath);
      }
      return {
        ...state,
        sessionId,
        threads: state.threads.map((thread) =>
          thread.id === threadId ? { ...thread, sessionId } : thread,
        ),
      };
    }
    case "SET_THREAD_WORKSPACE_PATH": {
      const { threadId, workspacePath } = action.payload;
      const target = state.threads.find((t) => t.id === threadId);
      if (target?.sessionId) {
        saveWorkspaceForSession(target.sessionId, workspacePath);
      }
      return {
        ...state,
        threads: state.threads.map((thread) =>
          thread.id === threadId ? { ...thread, workspacePath } : thread,
        ),
      };
    }
    case "HYDRATE_SESSIONS": {
      const workspaceMap = loadWorkspaceMap();
      const existingBySession = new Map(
        state.threads
          .filter((t) => t.sessionId)
          .map((t) => [t.sessionId as string, t]),
      );
      const localDrafts = state.threads.filter((t) => !t.sessionId);
      const syncedThreads: ConversationThread[] = [];
      for (const s of action.payload) {
        const sid = s.id ?? s.session_id;
        if (!sid) continue;
        const existing = existingBySession.get(sid);
        if (existing) {
          syncedThreads.push({
            ...existing,
            title: s.title || existing.title,
            updatedAt: s.updated_at || existing.updatedAt,
          });
        } else {
          syncedThreads.push({
            id: `session-${sid}`,
            sessionId: sid,
            title: s.title || DEFAULT_THREAD_TITLE,
            messages: [],
            workspacePath: workspaceMap[sid],
            updatedAt: s.updated_at || new Date().toISOString(),
          });
        }
      }
      const merged = [...localDrafts, ...syncedThreads];
      if (merged.length === 0) {
        return state;
      }
      const activeStillExists = merged.some((t) => t.id === state.activeThreadId);
      return {
        ...state,
        threads: merged,
        activeThreadId: activeStillExists ? state.activeThreadId : merged[0].id,
      };
    }
    case "HYDRATE_THREAD_MESSAGES": {
      const { threadId, messages } = action.payload;
      return {
        ...state,
        threads: state.threads.map((thread) =>
          thread.id === threadId && thread.messages.length === 0
            ? { ...thread, messages }
            : thread,
        ),
      };
    }
    case "DELETE_THREAD": {
      const remaining = state.threads.filter((t) => t.id !== action.payload);
      const nextThreads = remaining.length > 0 ? remaining : [createEmptyThread()];
      const nextActiveId =
        state.activeThreadId === action.payload ? nextThreads[0].id : state.activeThreadId;
      return {
        ...state,
        threads: nextThreads,
        activeThreadId: nextActiveId,
      };
    }
    case "APPEND_MESSAGE": {
      const { threadId, message } = action.payload;
      return {
        ...state,
        threads: state.threads.map((thread) => {
          if (thread.id !== threadId) {
            return thread;
          }
          const shouldRename =
            thread.title === DEFAULT_THREAD_TITLE &&
            message.role === "user" &&
            message.content.trim().length > 0;
          return {
            ...thread,
            title: shouldRename ? deriveThreadTitle(message.content) : thread.title,
            messages: [...thread.messages, message],
            updatedAt: message.createdAt || new Date().toISOString(),
          };
        }),
      };
    }
    case "UPDATE_LAST_ASSISTANT_MESSAGE": {
      const { threadId, patch } = action.payload;
      return {
        ...state,
        threads: state.threads.map((thread) => {
          if (thread.id !== threadId) {
            return thread;
          }
          const nextMessages = [...thread.messages];
          for (let i = nextMessages.length - 1; i >= 0; i -= 1) {
            if (nextMessages[i].role === "assistant") {
              nextMessages[i] = {
                ...nextMessages[i],
                ...patch,
              };
              return {
                ...thread,
                messages: nextMessages,
                updatedAt: new Date().toISOString(),
              };
            }
          }
          return thread;
        }),
      };
    }
    default:
      return state;
  }
}

export interface WorkbenchContextValue {
  state: WorkbenchState;
  setModels: (models: ModelInfo[]) => void;
  setHealth: (health: HealthResponse | null) => void;
  setSovereignty: (sovereignty: SovereigntyStatus | null) => void;
  refreshTelemetry: () => Promise<void>;
  beginStream: () => void;
  pushEvent: (event: StepEvent) => void;
  completeStream: (result?: TaskResult | null) => void;
  failStream: (message: string) => void;
  resetTask: () => void;
  createThread: () => string;
  selectThread: (id: string) => void;
  deleteThread: (id: string) => Promise<void>;
  loadSessions: () => Promise<void>;
  setThreadSessionId: (threadId: string, sessionId: string) => void;
  setThreadWorkspacePath: (threadId: string, workspacePath: string) => void;
  appendMessage: (threadId: string, message: ThreadMessage) => void;
  updateLastAssistantMessage: (
    threadId: string,
    patch: ThreadMessagePatch,
  ) => void;
}

const WorkbenchContext = createContext<WorkbenchContextValue | null>(null);

/** Root state provider for SovereignAI Workbench telemetry and task state. */
export function WorkbenchProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(workbenchReducer, initialState);

  const setModels = useCallback((models: ModelInfo[]) => {
    dispatch({ type: "SET_MODELS", payload: models });
  }, []);

  const setHealth = useCallback((health: HealthResponse | null) => {
    dispatch({ type: "SET_HEALTH", payload: health });
  }, []);

  const setSovereignty = useCallback((sovereignty: SovereigntyStatus | null) => {
    dispatch({ type: "SET_SOVEREIGNTY", payload: sovereignty });
  }, []);

  const beginStream = useCallback(() => {
    dispatch({ type: "STREAM_START" });
  }, []);

  const pushEvent = useCallback((event: StepEvent) => {
    dispatch({ type: "STREAM_EVENT", payload: event });
  }, []);

  const completeStream = useCallback((result?: TaskResult | null) => {
    dispatch({ type: "STREAM_COMPLETE", payload: result });
  }, []);

  const failStream = useCallback((message: string) => {
    dispatch({ type: "STREAM_ERROR", payload: message });
  }, []);

  const resetTask = useCallback(() => {
    dispatch({ type: "RESET_TASK" });
  }, []);

  const refreshTelemetry = useCallback(async () => {
    const [healthRes, sovereigntyRes, modelsRes] = await Promise.allSettled([
      getHealth(),
      getSovereignty(),
      listModels(),
    ]);
    if (healthRes.status === "fulfilled") {
      dispatch({ type: "SET_HEALTH", payload: healthRes.value });
    }
    if (sovereigntyRes.status === "fulfilled") {
      dispatch({ type: "SET_SOVEREIGNTY", payload: sovereigntyRes.value });
    }
    if (modelsRes.status === "fulfilled") {
      dispatch({ type: "SET_MODELS", payload: modelsRes.value });
    }
  }, []);

  const loadSessions = useCallback(async () => {
    try {
      const sessions = await listSessions();
      dispatch({ type: "HYDRATE_SESSIONS", payload: sessions });
    } catch {
      // Backend may be starting up; keep local state.
    }
  }, []);

  const createThread = useCallback(() => {
    const thread = createEmptyThread();
    dispatch({ type: "CREATE_THREAD", payload: thread });
    return thread.id;
  }, []);

  const selectThread = useCallback(
    (id: string) => {
      dispatch({ type: "SELECT_THREAD", payload: id });
      const target = state.threads.find((t) => t.id === id);
      if (target?.sessionId && target.messages.length === 0) {
        void getSession(target.sessionId)
          .then((detail) => {
            const loaded: ThreadMessage[] = (detail.messages ?? []).map((m, idx) => ({
              id: m.id ?? `${target.sessionId}-${idx}`,
              role: m.role,
              content: m.content,
              createdAt: m.created_at ?? new Date().toISOString(),
              intent: m.intent,
              mode: m.mode,
              status: m.status,
              toolCalls: m.tool_calls ?? [],
              modelsUsed:
                m.models_used && m.models_used.length > 0
                  ? m.models_used
                  : m.model_id
                    ? [m.model_id]
                    : [],
            }));
            dispatch({
              type: "HYDRATE_THREAD_MESSAGES",
              payload: { threadId: id, messages: loaded },
            });
          })
          .catch(() => {
            // Ignore transient load failures.
          });
      }
    },
    [state.threads],
  );

  const deleteThread = useCallback(
    async (id: string) => {
      const target = state.threads.find((t) => t.id === id);
      dispatch({ type: "DELETE_THREAD", payload: id });
      if (target?.sessionId) {
        saveWorkspaceForSession(target.sessionId, "");
        try {
          await deleteSession(target.sessionId);
        } catch {
          // Ignore if already deleted.
        }
      }
    },
    [state.threads],
  );

  const setThreadSessionId = useCallback((threadId: string, sessionId: string) => {
    dispatch({ type: "SET_THREAD_SESSION_ID", payload: { threadId, sessionId } });
  }, []);

  const setThreadWorkspacePath = useCallback((threadId: string, workspacePath: string) => {
    dispatch({
      type: "SET_THREAD_WORKSPACE_PATH",
      payload: { threadId, workspacePath },
    });
  }, []);

  const appendMessage = useCallback((threadId: string, message: ThreadMessage) => {
    dispatch({ type: "APPEND_MESSAGE", payload: { threadId, message } });
  }, []);

  const updateLastAssistantMessage = useCallback(
    (threadId: string, patch: ThreadMessagePatch) => {
      dispatch({
        type: "UPDATE_LAST_ASSISTANT_MESSAGE",
        payload: { threadId, patch },
      });
    },
    [],
  );

  const value: WorkbenchContextValue = {
    state,
    setModels,
    setHealth,
    setSovereignty,
    refreshTelemetry,
    beginStream,
    pushEvent,
    completeStream,
    failStream,
    resetTask,
    createThread,
    selectThread,
    deleteThread,
    loadSessions,
    setThreadSessionId,
    setThreadWorkspacePath,
    appendMessage,
    updateLastAssistantMessage,
  };

  return createElement(WorkbenchContext.Provider, { value }, children);
}

/** Access the global SovereignAI Workbench state and actions. */
export function useWorkbenchStore(): WorkbenchContextValue {
  const ctx = useContext(WorkbenchContext);
  if (!ctx) {
    throw new Error("useWorkbenchStore must be used within a WorkbenchProvider.");
  }
  return ctx;
}
