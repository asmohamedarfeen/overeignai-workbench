import { ShieldAlert, ShieldCheck } from "lucide-react";

export interface SovereigntyBadgeProps {
  airGapped?: boolean;
  externalCalls?: number;
  loading?: boolean;
}

/** Displays live air-gap and zero-egress sovereignty verification status. */
export function SovereigntyBadge({
  airGapped = true,
  externalCalls = 0,
  loading = false,
}: SovereigntyBadgeProps) {
  const isSovereign = airGapped && externalCalls === 0;

  return (
    <div
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium tracking-wide ${
        isSovereign
          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
          : "border-amber-500/30 bg-amber-500/10 text-amber-400"
      }`}
    >
      <span
        className={`h-2 w-2 rounded-full ${
          loading
            ? "animate-pulse bg-slate-400"
            : isSovereign
              ? "animate-pulse bg-emerald-400"
              : "bg-amber-400"
        }`}
      />
      {isSovereign ? (
        <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
      ) : (
        <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
      )}
      <span>{externalCalls} External Calls</span>
      <span className="hidden text-slate-400 sm:inline">
        · {airGapped ? "Air-Gapped" : "Egress Unverified"}
      </span>
    </div>
  );
}
