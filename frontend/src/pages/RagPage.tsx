import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from "react";
import {
  BookPlus,
  Database,
  FileText,
  FileUp,
  Search,
  Upload,
} from "lucide-react";
import { ingest, ingestFile, listDocuments, search } from "../services/ragService";
import type { RagDocumentMetadata, SearchHit } from "../types/api";
import { formatTimestamp } from "../utils/formatters";

type IngestMode = "file" | "text";

/** Local Hybrid RAG (FAISS + BM25 + RRF) knowledge base management and search page. */
export function RagPage() {
  const [documents, setDocuments] = useState<RagDocumentMetadata[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(true);

  const [ingestMode, setIngestMode] = useState<IngestMode>("file");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [title, setTitle] = useState("");
  const [source, setSource] = useState("");
  const [content, setContent] = useState("");
  const [ingesting, setIngesting] = useState(false);
  const [ingestNotice, setIngestNotice] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState(5);
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDocuments = useCallback(async () => {
    setLoadingDocs(true);
    try {
      const docs = await listDocuments();
      setDocuments(docs);
    } catch {
      setDocuments([]);
    } finally {
      setLoadingDocs(false);
    }
  }, []);

  useEffect(() => {
    void loadDocuments();
  }, [loadDocuments]);

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    setSelectedFile(e.target.files?.[0] ?? null);
    setIngestNotice(null);
    setError(null);
  };

  const handleIngestFile = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedFile) return;
    setIngesting(true);
    setError(null);
    setIngestNotice(null);
    try {
      const res = await ingestFile(selectedFile);
      setIngestNotice(
        `Indexed "${res.title}" (${res.chunks_indexed} chunks) locally.`,
      );
      setSelectedFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to ingest file.");
    } finally {
      setIngesting(false);
    }
  };

  const handleIngestText = async (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !content.trim()) return;
    setIngesting(true);
    setError(null);
    setIngestNotice(null);
    try {
      const res = await ingest({
        title: title.trim(),
        source: source.trim() || "manual-entry",
        content: content.trim(),
      });
      setIngestNotice(
        `Indexed "${res.title}" (${res.chunks_indexed} chunks) locally.`,
      );
      setTitle("");
      setSource("");
      setContent("");
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to ingest text.");
    } finally {
      setIngesting(false);
    }
  };

  const handleSearch = async (e: FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setError(null);
    try {
      const res = await search({ query: query.trim(), top_k: topK });
      setHits(res.hits);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Hybrid search failed.");
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-slate-100">
            Knowledge Base
          </h1>
          <p className="text-xs text-slate-400">
            Local hybrid RAG index combining FAISS vector similarity and BM25 lexical search.
          </p>
        </div>
        <span className="rounded-full border border-slate-800 bg-[var(--bg-surface)] px-3 py-1 font-mono text-xs tabular-nums text-slate-300">
          {documents.length} document{documents.length === 1 ? "" : "s"} indexed
        </span>
      </div>

      {/* Prominent Ingested Knowledge Table */}
      <section className="space-y-3 rounded-xl border border-slate-800/90 bg-[var(--bg-surface)] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Ingested Knowledge
            </h2>
          </div>
        </div>

        {loadingDocs ? (
          <p className="py-4 text-xs text-slate-500">Loading indexed documents...</p>
        ) : documents.length === 0 ? (
          <p className="py-4 text-xs text-slate-500">
            No documents indexed yet. Upload a file or paste text below to build your
            local FAISS + BM25 knowledge base.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-500">
                  <th scope="col" className="py-2 pr-4 font-medium">Title</th>
                  <th scope="col" className="py-2 pr-4 font-medium">Source</th>
                  <th scope="col" className="py-2 pr-4 font-medium">Chunks</th>
                  <th scope="col" className="py-2 font-medium">Created At</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {documents.map((doc, idx) => {
                  const createdAt =
                    typeof doc.created_at === "string"
                      ? formatTimestamp(doc.created_at)
                      : "—";
                  return (
                    <tr
                      key={doc.doc_id ?? `${doc.title}-${idx}`}
                      className="text-slate-300 hover:bg-slate-900/50"
                    >
                      <td className="py-2.5 pr-4 font-medium text-slate-100">
                        <span className="inline-flex items-center gap-2">
                          <FileText className="h-3.5 w-3.5 shrink-0 text-cyan-400" />
                          <span>{doc.title ?? "Untitled"}</span>
                        </span>
                      </td>
                      <td className="py-2.5 pr-4 font-mono text-[11px] text-slate-400">
                        {doc.source ?? "local"}
                      </td>
                      <td className="py-2.5 pr-4 font-mono text-[11px] tabular-nums text-emerald-400">
                        {doc.chunks_indexed ?? "—"}
                      </td>
                      <td className="py-2.5 font-mono text-[11px] tabular-nums text-slate-500">
                        {createdAt}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Ingestion Panel: File Upload + Paste Text */}
        <section className="h-fit space-y-4 rounded-xl border border-slate-800/90 bg-[var(--bg-surface)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <BookPlus className="h-4 w-4 text-emerald-400" />
              <h2 className="text-sm font-semibold text-slate-100">
                Ingest Knowledge
              </h2>
            </div>

            <div className="flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
              <button
                type="button"
                aria-pressed={ingestMode === "file"}
                onClick={() => setIngestMode("file")}
                className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 transition ${
                  ingestMode === "file"
                    ? "bg-cyan-500/20 text-cyan-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <FileUp className="h-3 w-3" />
                Upload File
              </button>
              <button
                type="button"
                aria-pressed={ingestMode === "text"}
                onClick={() => setIngestMode("text")}
                className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 transition ${
                  ingestMode === "text"
                    ? "bg-cyan-500/20 text-cyan-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <FileText className="h-3 w-3" />
                Paste Text
              </button>
            </div>
          </div>

          {ingestMode === "file" ? (
            <form onSubmit={handleIngestFile} className="space-y-3">
              <label className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-slate-700 bg-slate-950/70 px-4 py-8 text-center transition hover:border-cyan-500/50">
                <Upload className="h-6 w-6 text-cyan-400" />
                <div className="text-xs font-medium text-slate-200">
                  {selectedFile
                    ? selectedFile.name
                    : "Click to select a document (.txt, .md, .pdf, .docx)"}
                </div>
                <div className="text-[11px] text-slate-500">
                  Chunked and embedded 100% locally via Ollama nomic-embed-text
                </div>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".txt,.md,.pdf,.docx"
                  onChange={handleFileChange}
                  className="hidden"
                />
              </label>

              <button
                type="submit"
                disabled={ingesting || !selectedFile}
                className="rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
              >
                {ingesting ? "Indexing File..." : "Upload & Index Locally"}
              </button>
            </form>
          ) : (
            <form onSubmit={handleIngestText} className="space-y-3">
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Document title (e.g., Q4 Security Policy)"
                required
                className="w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
              />
              <input
                type="text"
                value={source}
                onChange={(e) => setSource(e.target.value)}
                placeholder="Source identifier (e.g., internal-wiki)"
                className="w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
              />
              <textarea
                rows={5}
                value={content}
                onChange={(e) => setContent(e.target.value)}
                placeholder="Paste document text to chunk and index locally..."
                required
                className="w-full rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
              />

              <button
                type="submit"
                disabled={ingesting}
                className="rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
              >
                {ingesting ? "Indexing..." : "Ingest into Local Index"}
              </button>
            </form>
          )}

          {ingestNotice && (
            <p className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
              {ingestNotice}
            </p>
          )}
        </section>

        {/* Hybrid Search Panel */}
        <section className="space-y-4 rounded-xl border border-slate-800 bg-[#0b1120] p-4 h-fit">
          <div className="flex items-center gap-2 border-b border-slate-800 pb-3">
            <Search className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Hybrid Search (FAISS + BM25 RRF)
            </h2>
          </div>

          <form onSubmit={handleSearch} className="flex flex-wrap gap-2">
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Query local knowledge base..."
              className="min-w-0 flex-1 rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
            <select
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-2 text-xs text-slate-200"
            >
              {[3, 5, 10].map((k) => (
                <option key={k} value={k}>
                  Top {k}
                </option>
              ))}
            </select>
            <button
              type="submit"
              disabled={searching || !query.trim()}
              className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-4 py-2 text-xs font-semibold text-cyan-300 transition hover:bg-cyan-500/25 disabled:opacity-50"
            >
              {searching ? "Searching..." : "Search"}
            </button>
          </form>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
              {error}
            </div>
          )}

          <div className="space-y-3">
            {hits.length === 0 ? (
              <p className="py-6 text-center text-xs text-slate-500">
                Enter a query to retrieve ranked citations using Reciprocal Rank Fusion.
              </p>
            ) : (
              hits.map((hit) => (
                <div
                  key={`${hit.doc_id}-${hit.chunk_index}`}
                  className="space-y-1.5 rounded-lg border border-slate-800 bg-slate-950/80 p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="font-semibold text-slate-200">
                      {hit.title}{" "}
                      <span className="font-mono text-[11px] font-normal text-slate-400">
                        [{hit.source} · chunk #{hit.chunk_index}]
                      </span>
                    </div>
                    <span className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 font-mono text-[11px] text-amber-300">
                      RRF {hit.score.toFixed(4)}
                    </span>
                  </div>
                  <p className="whitespace-pre-wrap text-xs leading-relaxed text-slate-300">
                    {hit.content}
                  </p>
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
