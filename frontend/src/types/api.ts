/** Task types supported by the local Model Router. */
export type TaskType =
  | "routing"
  | "summarization"
  | "planning"
  | "coding"
  | "vision"
  | "ocr"
  | "embeddings";

/** Metadata describing a locally registered AI model. */
export interface ModelInfo {
  id: string;
  role: string;
  capabilities: string[];
  ram_gb: number;
  num_ctx: number;
  resident: boolean;
  supports_tools?: boolean;
  prompt_template?: string | null;
  temperature?: number | null;
}

/** Input payload for selecting the optimal local model. */
export interface RouteRequest {
  prompt: string;
  task_hint?: TaskType | null;
  has_image?: boolean;
}

/** Routing decision returned by the Model Router. */
export interface RouteDecision {
  model_id: string;
  role: string;
  task_type: TaskType;
  rationale: string;
  estimated_ram_gb: number;
  num_ctx: number;
  supports_tools?: boolean;
  prompt_template?: string | null;
  temperature?: number | null;
}

/** Lightweight conversation turn sent as history context to the task runner. */
export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

/** Agent execution mode selected by the user or defaulted to auto-detection. */
export type AgentMode = "auto" | "chat" | "build" | "plan";

/** Classified intent for a task turn. */
export type IntentKind = "chat" | "agent";

/** Input payload for executing a local agent or chat task. */
export interface TaskRequest {
  prompt: string;
  session_id?: string | null;
  mode?: AgentMode;
  file_path?: string | null;
  workspace_path?: string | null;
  max_steps?: number;
  thinking?: boolean;
  history?: ChatMessage[];
}

/** Structured record of a single tool invocation during an agent turn. */
export interface ToolCallRecord {
  call_id: string;
  tool_name: string;
  args: Record<string, unknown>;
  status: string;
  output_summary: string;
  model_id?: string | null;
  duration_ms?: number | null;
  phase?: string | null;
}

/** Persisted message within a local Workbench conversation thread. */
export interface ThreadMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: string;
  intent?: IntentKind;
  mode?: AgentMode;
  profile?: string | null;
  taskType?: string | null;
  rationale?: string | null;
  status?: string;
  toolCalls?: ToolCallRecord[];
  modelsUsed?: string[];
  externalCalls?: number;
  attachmentName?: string;
}

/** Multi-turn conversation thread managed in the Workbench store. */
export interface ConversationThread {
  id: string;
  sessionId?: string;
  title: string;
  messages: ThreadMessage[];
  workspacePath?: string;
  updatedAt: string;
}

/** Known SSE event names emitted by POST /api/v1/tasks/stream. */
export type WorkbenchStepEventName =
  | "session_started"
  | "tool_call"
  | "tool_result"
  | "model_switched"
  | "task_completed"
  | "task_error";

/** Payload emitted with the session_started SSE event. */
export interface SessionStartedEventData {
  session_id?: string;
  task_id?: string;
  mode?: AgentMode;
  intent?: IntentKind;
  model_id?: string;
  rationale?: string;
  task_type?: string;
  profile?: string;
  estimated_ram_gb?: number;
  num_ctx?: number;
}

/** Payload emitted with the model_switched SSE event. */
export interface ModelSwitchedEventData {
  from_model: string;
  to_model: string;
  reason: string;
  role?: string;
}

/** Server-Sent Event payload emitted during task streaming. */
export interface StepEvent {
  event: WorkbenchStepEventName | (string & {});
  data: Record<string, unknown>;
}

/** Final aggregated result returned after task completion. */
export interface TaskResult {
  task_id: string;
  session_id: string;
  status: string;
  mode: AgentMode;
  intent: IntentKind;
  final_output: string;
  tool_calls: ToolCallRecord[];
  models_used: string[];
  external_calls: number;
}

/** Summary metadata for a persisted backend session. */
export interface SessionInfo {
  id?: string;
  session_id?: string;
  title?: string;
  mode?: AgentMode;
  created_at?: string;
  updated_at?: string;
  message_count?: number;
}

/** Single message record returned inside a backend SessionDetail payload. */
export interface SessionMessageRecord {
  id?: string;
  role: "user" | "assistant";
  content: string;
  created_at?: string;
  intent?: IntentKind;
  mode?: AgentMode;
  status?: string;
  model_id?: string | null;
  tool_calls?: ToolCallRecord[];
  models_used?: string[];
}

/** Detailed backend session payload including conversation history. */
export interface SessionDetail extends SessionInfo {
  messages?: SessionMessageRecord[];
}

/** Request payload for ingesting text into the local RAG index. */
export interface IngestRequest {
  title: string;
  content: string;
  source?: string;
  metadata?: Record<string, string>;
}

/** Response returned after indexing a document. */
export interface IngestResponse {
  doc_id: string;
  title: string;
  chunks_indexed: number;
}

/** Request payload for hybrid dense + lexical search. */
export interface SearchRequest {
  query: string;
  top_k?: number;
}

/** A single ranked chunk returned from hybrid search. */
export interface SearchHit {
  doc_id: string;
  title: string;
  source: string;
  chunk_index: number;
  content: string;
  score: number;
}

/** Response containing ranked search hits for a query. */
export interface SearchResponse {
  query: string;
  hits: SearchHit[];
}

/** Metadata entry for an indexed RAG document. */
export interface RagDocumentMetadata {
  doc_id?: string;
  title?: string;
  source?: string;
  chunks_indexed?: number;
  [key: string]: unknown;
}

/** Supported sandbox execution runtimes. */
export type SandboxLanguage = "python" | "bash";

/** Request payload for executing code inside an isolated Docker container. */
export interface SandboxExecRequest {
  code: string;
  language?: SandboxLanguage;
  timeout_seconds?: number;
  memory_limit?: string;
  cleanup_image?: boolean;
}

/** Result returned from an isolated sandbox execution. */
export interface SandboxExecResult {
  status: "completed" | "failed" | "unavailable";
  exit_code: number;
  stdout: string;
  stderr: string;
  network_mode: string;
  duration_ms: number;
  image_cleaned?: boolean;
}

/** Supported deliverable document formats. */
export type DocumentFormat = "docx" | "pptx" | "xlsx" | "md" | "json";

/** A single structured section within a generated document. */
export interface DocumentSection {
  heading: string;
  body?: string;
  bullets?: string[];
  table?: string[][];
}

/** Request payload for generating a deliverable document. */
export interface GenerateDocumentRequest {
  title: string;
  format: DocumentFormat;
  sections?: DocumentSection[];
  filename?: string | null;
}

/** Response metadata for a generated deliverable document. */
export interface GenerateDocumentResponse {
  filename: string;
  format: DocumentFormat;
  file_path: string;
  size_bytes: number;
}

/** Single recognized text block with its confidence score. */
export interface OCRTextBlock {
  text: string;
  confidence: number;
}

/** Structured response returned by OCR extraction. */
export interface OCRResponse {
  text: string;
  blocks: OCRTextBlock[];
  engine: string;
}

/** Response payload returned by local vision-language image analysis. */
export interface VisionAnalyzeResponse {
  model: string;
  analysis: string;
  image_filename: string;
}

/** Single structured audit log entry. */
export interface AuditEntry {
  id: string;
  timestamp: string;
  actor: string;
  action: string;
  module: string;
  status: string;
  details: Record<string, unknown>;
}

/** Real-time air-gap and local inference sovereignty status. */
export interface SovereigntyStatus {
  air_gapped: boolean;
  external_calls: number;
  blocked_attempts: number;
  local_calls: number;
  ollama_base_url: string;
  recent_events: Array<Record<string, unknown>>;
}

/** Health check payload returned by GET /health. */
export interface HealthResponse {
  status: string;
  app_name: string;
  settings: {
    ollama_base_url: string;
    models_registry_path: string;
    max_agent_steps: number;
    audit_log_path: string;
  };
  sovereignty: {
    air_gapped: boolean;
    external_calls: number;
    blocked_attempts: number;
    local_calls: number;
  };
}
