import type { AuditEntry, SovereigntyStatus } from "../types/api";
import { requestJson } from "./apiClient";

export interface GetAuditEventsParams {
  limit?: number;
  module?: string;
}

/** Fetch recent audit log events, optionally filtered by module and limit. */
export function getEvents(params: GetAuditEventsParams = {}): Promise<AuditEntry[]> {
  const query = new URLSearchParams();
  if (params.limit !== undefined) {
    query.set("limit", String(params.limit));
  }
  if (params.module) {
    query.set("module", params.module);
  }
  const qs = query.toString();
  const path = qs ? `/api/v1/audit/events?${qs}` : "/api/v1/audit/events";
  return requestJson<AuditEntry[]>(path, { method: "GET" });
}

/** Fetch real-time air-gap sovereignty status and egress telemetry. */
export function getSovereignty(): Promise<SovereigntyStatus> {
  return requestJson<SovereigntyStatus>("/api/v1/audit/sovereignty", {
    method: "GET",
  });
}
