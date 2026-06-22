import { FileText, Hash } from "lucide-react";

/**
 * SourceCard — a single retrieved chunk.
 *
 * Shows the filename, optional page badge, the two-stage scores (Feature #2):
 *   • Retrieval — stage-1 score (semantic / BM25 / hybrid-RRF), 0–1 normalized
 *   • Rerank    — stage-2 cross-encoder score, 0–1 (only if reranking was on)
 * Both bars are color-coded (green > 0.8, yellow > 0.6, red below) plus a text
 * preview of the chunk.
 */
export default function SourceCard({ index, source }) {
  const { source_file, page_number, text } = source;
  // `retrieval_score` is the new field; fall back to legacy `similarity`.
  const retrieval = source.retrieval_score ?? source.similarity ?? 0;
  const rerank = source.rerank_score; // may be null/undefined if rerank off

  const preview = (text || "").slice(0, 100).trim();
  const hasPage = page_number !== undefined && page_number !== null && page_number !== -1;

  return (
    <div className="rounded-lg border border-base-700 bg-base-900/70 p-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-1.5">
          <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded bg-base-700 text-[10px] text-gray-400">
            {index}
          </span>
          <FileText className="h-3.5 w-3.5 shrink-0 text-accent-soft" />
          <span className="truncate text-xs font-medium text-gray-200">{source_file}</span>
        </div>
        {hasPage && (
          <span className="flex shrink-0 items-center gap-0.5 rounded bg-base-700 px-1.5 py-0.5 text-[10px] text-gray-300">
            <Hash className="h-2.5 w-2.5" />
            p.{page_number}
          </span>
        )}
      </div>

      {/* Two-stage score bars */}
      <div className="mt-2.5 space-y-1.5">
        <ScoreBar label="Retrieval" value={retrieval} />
        {rerank !== null && rerank !== undefined && (
          <ScoreBar label="Rerank" value={rerank} />
        )}
      </div>

      {preview && (
        <p className="mt-2 text-[11px] leading-relaxed text-gray-400">
          “{preview}
          {(text || "").length > 100 ? "…" : ""}”
        </p>
      )}
    </div>
  );
}

function ScoreBar({ label, value }) {
  const pct = Math.round((value ?? 0) * 100);
  let barColor = "bg-red-500";
  let textColor = "text-red-600";
  if (value > 0.8) {
    barColor = "bg-green-500";
    textColor = "text-green-600";
  } else if (value > 0.6) {
    barColor = "bg-yellow-500";
    textColor = "text-yellow-600";
  }

  return (
    <div className="flex items-center gap-2">
      <span className="w-14 shrink-0 text-[10px] uppercase tracking-wide text-gray-500">
        {label}
      </span>
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-base-700">
        <div className={`h-full rounded-full ${barColor} transition-all`} style={{ width: `${pct}%` }} />
      </div>
      <span className={`w-9 text-right font-mono text-[11px] font-medium ${textColor}`}>{pct}%</span>
    </div>
  );
}
