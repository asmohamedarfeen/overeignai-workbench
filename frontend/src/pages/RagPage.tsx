import { useEffect, useState, type FormEvent } from "react";
import { BookPlus, FileText, Search } from "lucide-react";
import { ingest, listDocuments, search } from "../services/ragService";
import type { RagDocumentMetadata, SearchHit } from "../types/api";

/** Local Hybrid RAG (FAISS + BM25 + RRF) ingestion and search page. */
export function RagPage() {
  const [title, setTitle] = useState("");
  const [source, setSource] = useState("");
  const [content, setContent] = useState("");
  const [ingesting, setIngesting] = useState(false);
  const [ingestNotice, setIngestNotice] = useState<string | null>(null);

  const [documents, setDocuments] = useState<RagDocumentMetadata[]>([]);
  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState(5);
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDocuments = async () => {
    try {
      const docs = await listDocuments();
      setDocuments(docs);
    } catch {
      setDocuments([]);
    }
  };

  useEffect(() => {
    void loadDocuments();
  }, []);

  const handleIngest = async (e: FormEvent) => {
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
      setIngestNotice(`Indexed "${res.title}" (${res.chunks_indexed} chunks).`);
      setTitle("");
      setSource("");
      setContent("");
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to ingest document.");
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
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="space-y-6">
        <form
          onSubmit={handleIngest}
          className="space-y-3 rounded-xl border border-slate-800 bg-[#0b1120] p-4"
        >
          <div className="flex items-center gap-2 border-b border-slate-800 pb-2">
            <BookPlus className="h-4 w-4 text-emerald-400" />
            <h2 className="text-sm font-semibold text-slate-100">Ingest Document</h2>
          </div>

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
            className="rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
          >
            {ingesting ? "Indexing..." : "Ingest into Local Index"}
          </button>

          {ingestNotice && (
            <p className="text-xs text-emerald-400">{ingestNotice}</p>
          )}
        </form>

        <section className="space-y-3 rounded-xl border border-slate-800 bg-[#0b1120] p-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-2">
            <h2 className="text-sm font-semibold text-slate-100">Indexed Documents</h2>
            <span className="font-mono text-xs text-slate-400">{documents.length} total</span>
          </div>
          {documents.length === 0 ? (
            <p className="text-xs text-slate-500">No documents indexed yet.</p>
          ) : (
            <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
              {documents.map((doc, idx) => (
                <div
                  key={doc.doc_id ?? `${doc.title}-${idx}`}
                  className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/80 px-3 py-2 text-xs"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <FileText className="h-3.5 w-3.5 shrink-0 text-cyan-400" />
                    <div className="truncate">
                      <span className="font-medium text-slate-200">
                        {doc.title ?? "Untitled"}
                      </span>
                      <span className="ml-2 font-mono text-[11px] text-slate-500">
                        {doc.source ?? "local"}
                      </span>
                    </div>
                  </div>
                  {doc.chunks_indexed !== undefined && (
                    <span className="shrink-0 font-mono text-[11px] text-slate-400">
                      {doc.chunks_indexed} chunks
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="space-y-4 rounded-xl border border-slate-800 bg-[#0b1120] p-4 h-fit">
        <div className="flex items-center gap-2 border-b border-slate-800 pb-2">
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
              <option key={k} value={k}>Top {k}</option>
            ))}
          </select>
          <button
            type="submit"
            disabled={searching || !query.trim()}
            className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-4 py-2 text-xs font-semibold text-cyan-300 hover:bg-cyan-500/25 disabled:opacity-50"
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
  );
}
