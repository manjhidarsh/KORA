import { useState } from "react";
import { Bot, User, ChevronDown, FileText, Search, ThumbsUp, ThumbsDown } from "lucide-react";
import { api } from "../api";
import SourceCard from "./SourceCard";

/**
 * MessageBubble — one chat turn.
 *
 * Adds: corrected-query banner (Feature #3), streaming caret (Feature #5),
 * and 👍/👎 feedback (Feature #7) on assistant messages.
 */
export default function MessageBubble({
  role,
  content,
  sources = [],
  confidence,
  isError,
  streaming,
  correctedQuery,
  sessionId,
  question,
}) {
  const isUser = role === "user";

  if (isUser) {
    return (
      <div className="flex animate-fade-in items-start justify-end gap-3">
        <div className="max-w-xl rounded-2xl rounded-tr-sm bg-accent px-4 py-2.5 text-sm leading-relaxed text-white shadow">
          {content}
        </div>
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-base-700">
          <User className="h-4 w-4 text-gray-300" />
        </div>
      </div>
    );
  }

  return (
    <div className="flex animate-fade-in items-start gap-3">
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-base-700">
        <Bot className="h-4 w-4 text-accent-soft" />
      </div>
      <div className="min-w-0 max-w-2xl flex-1">
        {/* Corrected query banner (Feature #3) */}
        {correctedQuery && (
          <div className="mb-1.5 flex items-center gap-1.5 text-[11px] text-gray-500">
            <Search className="h-3 w-3" />
            Searching for: <span className="text-accent-soft">{correctedQuery}</span>
          </div>
        )}

        <div
          className={`rounded-2xl rounded-tl-sm border px-4 py-3 text-sm leading-relaxed ${
            isError
              ? "border-red-500/40 bg-red-500/10 text-red-600"
              : "border-base-700 bg-base-800 text-gray-100"
          }`}
        >
          <p className="whitespace-pre-wrap">
            {content}
            {streaming && <span className="ml-0.5 inline-block animate-pulse-soft">▋</span>}
          </p>
          {typeof confidence === "number" && !isError && <ConfidenceTag value={confidence} />}
        </div>

        {sources.length > 0 && <SourcesSection sources={sources} />}

        {/* Feedback (Feature #7) — only on finished, non-error answers */}
        {!streaming && !isError && content && question && (
          <FeedbackButtons question={question} answer={content} sessionId={sessionId} />
        )}
      </div>
    </div>
  );
}

function ConfidenceTag({ value }) {
  const pct = Math.round(value * 100);
  const tone =
    value >= 0.7 ? "text-green-600" : value >= 0.5 ? "text-yellow-600" : "text-red-600";
  return (
    <div className="mt-2 border-t border-base-700 pt-2 text-[11px] text-gray-500">
      Retrieval confidence: <span className={`font-mono ${tone}`}>{pct}%</span>
    </div>
  );
}

function SourcesSection({ sources }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-2">
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1.5 rounded-lg px-1 py-1 text-xs font-medium text-gray-400 transition hover:text-gray-200"
      >
        <FileText className="h-3.5 w-3.5" />
        {sources.length} source{sources.length > 1 ? "s" : ""}
        <ChevronDown className={`h-3.5 w-3.5 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <div className="mt-2 space-y-2">
          {sources.map((s, i) => (
            <SourceCard key={i} index={i + 1} source={s} />
          ))}
        </div>
      )}
    </div>
  );
}

function FeedbackButtons({ question, answer, sessionId }) {
  const [sent, setSent] = useState(false);

  // Once a rating is chosen, the control disappears entirely.
  if (sent) return null;

  const submit = (feedback) => {
    setSent(true);
    api
      .sendFeedback({ question, answer, feedback, session_id: sessionId })
      .catch(() => {}); // fire-and-forget; UI already dismissed
  };

  return (
    <div className="mt-2 flex items-center gap-2 px-1">
      <span className="text-[11px] text-gray-600">Was this helpful?</span>
      <button
        onClick={() => submit("helpful")}
        className="flex items-center gap-1 rounded-md border border-base-700 px-1.5 py-0.5 text-[11px] text-gray-400 transition hover:border-green-500/40 hover:text-green-600"
        title="Helpful"
      >
        <ThumbsUp className="h-3 w-3" />
      </button>
      <button
        onClick={() => submit("not_helpful")}
        className="flex items-center gap-1 rounded-md border border-base-700 px-1.5 py-0.5 text-[11px] text-gray-400 transition hover:border-red-500/40 hover:text-red-600"
        title="Not helpful"
      >
        <ThumbsDown className="h-3 w-3" />
      </button>
    </div>
  );
}
