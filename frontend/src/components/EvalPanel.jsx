import { useState } from "react";
import { BarChart3, Loader2, Play, ChevronDown, Trophy } from "lucide-react";
import { api } from "../api";

const MODE_LABELS = { semantic: "Semantic", bm25: "BM25", hybrid: "Hybrid" };

/**
 * EvalPanel — auto-generates test questions from the indexed corpus, then
 * compares retrieval modes (Semantic / BM25 / Hybrid) on precision +
 * faithfulness and highlights the best mode.
 */
export default function EvalPanel() {
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [showQuestions, setShowQuestions] = useState(false);

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      setReport(await api.evaluate());
    } catch (e) {
      setError(e.message);
      setReport(null);
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="rounded-2xl border border-base-700 bg-base-900/50 p-4">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="flex items-center gap-1.5 font-display text-sm font-semibold text-gray-900">
          <BarChart3 className="h-4 w-4 text-accent-soft" />
          Evaluation
        </h2>
        <button
          onClick={run}
          disabled={loading}
          className="flex items-center gap-1.5 rounded-lg bg-accent px-2.5 py-1.5 text-xs font-medium text-white transition hover:bg-accent-hover disabled:opacity-50"
        >
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
          {loading ? "Running…" : "Run Eval"}
        </button>
      </div>

      <p className="mb-3 text-[11px] leading-relaxed text-gray-500">
        Auto-generates questions from your docs, then compares retrieval modes on
        precision &amp; faithfulness.
      </p>

      {loading && (
        <p className="text-[11px] text-gray-500">
          Generating questions and scoring 3 modes… this runs several model calls.
        </p>
      )}

      {error && <p className="text-xs text-red-600">{error}</p>}

      {report && report.modes?.length > 0 && (
        <>
          {/* Best mode banner */}
          <div className="mb-2.5 flex items-center gap-1.5 rounded-lg border border-accent/40 bg-accent/10 px-3 py-1.5 text-xs">
            <Trophy className="h-3.5 w-3.5 text-accent-soft" />
            <span className="text-gray-300">Best mode:</span>
            <span className="font-semibold text-gray-900">{MODE_LABELS[report.best_mode]}</span>
          </div>

          {/* Mode comparison table */}
          <div className="overflow-hidden rounded-lg border border-base-700">
            <table className="w-full text-left text-[11px]">
              <thead className="bg-base-900 text-gray-400">
                <tr>
                  <th className="px-2 py-1.5 font-medium">Mode</th>
                  <th className="px-2 py-1.5 text-center font-medium">Precision</th>
                  <th className="px-2 py-1.5 text-center font-medium">Faithfulness</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-base-700">
                {report.modes.map((r) => {
                  const best = r.mode === report.best_mode;
                  return (
                    <tr key={r.mode} className={best ? "bg-accent/10" : "bg-base-800"}>
                      <td className="px-2 py-1.5 font-medium text-gray-200">
                        {MODE_LABELS[r.mode]}
                        {best && <span className="ml-1 text-accent-soft">★</span>}
                      </td>
                      <td className="px-2 py-1.5 text-center">
                        <Score value={r.avg_precision} />
                      </td>
                      <td className="px-2 py-1.5 text-center">
                        <Score value={r.avg_faithfulness} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Collapsible: the auto-generated questions used */}
          {report.questions?.length > 0 && (
            <div className="mt-2">
              <button
                onClick={() => setShowQuestions((v) => !v)}
                className="flex items-center gap-1 text-[11px] text-gray-500 transition hover:text-gray-300"
              >
                {report.questions.length} questions used
                <ChevronDown className={`h-3 w-3 transition-transform ${showQuestions ? "rotate-180" : ""}`} />
              </button>
              {showQuestions && (
                <ul className="mt-1.5 space-y-1">
                  {report.questions.map((q, i) => (
                    <li key={i} className="text-[11px] leading-snug text-gray-400">
                      • {q}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </>
      )}

      {report && report.modes?.length === 0 && (
        <p className="text-[11px] text-gray-500">
          Nothing indexed yet — upload a document first.
        </p>
      )}
    </section>
  );
}

function Score({ value }) {
  // Color band: green ≥ 0.7, yellow ≥ 0.4, red below.
  const tone =
    value >= 0.7
      ? "bg-green-500/15 text-green-600"
      : value >= 0.4
      ? "bg-yellow-500/15 text-yellow-600"
      : "bg-red-500/15 text-red-600";
  return (
    <span className={`inline-block rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${tone}`}>
      {value}
    </span>
  );
}
