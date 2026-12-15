import { Download, FileText } from "lucide-react";
import { getDownloadUrl } from "../services/toolsService";
import type { GenerateDocumentResponse } from "../types/api";
import { formatBytes } from "../utils/formatters";

export interface DeliverableCardProps {
  document: GenerateDocumentResponse;
}

/** Displays metadata and a local download link for a generated deliverable. */
export function DeliverableCard({ document }: DeliverableCardProps) {
  const downloadUrl = getDownloadUrl(document.filename);

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/90 p-3">
      <div className="flex items-start gap-3">
        <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 p-2 text-cyan-400">
          <FileText className="h-4 w-4" />
        </div>
        <div>
          <div className="flex items-center gap-2">
            <span className="font-mono text-sm font-medium text-slate-100">
              {document.filename}
            </span>
            <span className="rounded border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-amber-400">
              {document.format}
            </span>
          </div>
          <p className="mt-0.5 font-mono text-xs text-slate-400">
            {formatBytes(document.size_bytes)} · {document.file_path}
          </p>
        </div>
      </div>

      <a
        href={downloadUrl}
        download={document.filename}
        className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-300 transition hover:bg-emerald-500/25"
      >
        <Download className="h-3.5 w-3.5" />
        Download
      </a>
    </div>
  );
}
