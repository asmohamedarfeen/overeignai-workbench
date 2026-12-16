import { Cpu } from "lucide-react";
import { formatRamGb } from "../utils/formatters";

export interface ModelBadgeProps {
  modelId: string;
  role?: string;
  ramGb?: number;
  resident?: boolean;
}

/** Compact industrial badge identifying a local Ollama model and memory footprint. */
export function ModelBadge({ modelId, role, ramGb, resident }: ModelBadgeProps) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5 rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1 text-xs font-medium text-cyan-300">
      <Cpu className="h-3.5 w-3.5 shrink-0 text-cyan-400" />
      <span className="font-mono">{modelId}</span>
      {role && <span className="text-slate-400">({role})</span>}
      {ramGb !== undefined && (
        <span className="rounded bg-slate-900/90 px-1.5 py-0.5 font-mono text-[11px] tabular-nums text-slate-300">
          {formatRamGb(ramGb)}
        </span>
      )}
      {resident && (
        <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-emerald-400">
          Resident
        </span>
      )}
    </span>
  );
}
