import { useState, useRef, useEffect, useCallback } from "react";
import { Send, Trash2, Bot, Layers } from "lucide-react";
import { api } from "../api";
import MessageBubble from "./MessageBubble";
import Logo from "./Logo";

const MODES = [
  { id: "semantic", label: "Semantic", hint: "Vector search — understands meaning & synonyms." },
  { id: "bm25", label: "BM25", hint: "Keyword search — nails exact terms & rare tokens." },
  { id: "hybrid", label: "Hybrid", hint: "Fuses both with RRF — best of both worlds." },
];

/**
 * ChatWindow — right-hand conversation panel.
 *
 * Handles: streaming SSE responses (Feature #5), retrieval-mode toggle
 * (Feature #1), corrected-query banner (Feature #3), per-session history load
 * (Feature #4), and feedback wiring (Feature #7).
 */
export default function ChatWindow({
  health,
  sessionId,
  onEnsureSession,
  retrievalMode,
  setRetrievalMode,
  useRerank,
  setUseRerank,
  onTurnComplete,
}) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState(null);
  const scrollRef = useRef(null);
  // Set when a session is created during send(), so the history-load effect
  // below doesn't fire and wipe the message we're mid-way through sending.
  const justCreatedRef = useRef(false);

  // Load this session's history whenever the active session changes.
  useEffect(() => {
    if (justCreatedRef.current) {
      justCreatedRef.current = false;
      return;
    }
    if (!sessionId) {
      setMessages([]);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const { messages: hist } = await api.sessionMessages(sessionId);
        if (!cancelled) {
          setMessages(
            hist.map((m) => ({
              role: m.role,
              content: m.content,
              sources: m.sources || [],
            }))
          );
        }
      } catch {
        if (!cancelled) setMessages([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [sessionId]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, loading, streaming]);

  const send = useCallback(async () => {
    const question = input.trim();
    if (!question || loading || streaming) return;

    // Ensure a session exists (creates one lazily for the first message in an
    // empty workspace) and use its id for this turn.
    let sid = sessionId;
    if (!sid) {
      justCreatedRef.current = true;
      sid = await onEnsureSession();
    }

    setError(null);
    const history = messages.map((m) => ({ role: m.role, content: m.content }));
    setMessages((prev) => [...prev, { role: "user", content: question }]);
    setInput("");
    setLoading(true);

    // Insert a placeholder assistant message we'll fill as tokens arrive.
    const assistantIndex = messages.length + 1;
    setMessages((prev) => [
      ...prev,
      { role: "assistant", content: "", sources: [], streaming: true, correctedQuery: null },
    ]);

    let firstToken = false;
    try {
      await api.chatStream(
        question,
        history,
        { mode: retrievalMode, useRerank, sessionId: sid },
        {
          onMeta: (evt) => {
            if (evt.corrected_query) {
              setMessages((prev) =>
                patch(prev, assistantIndex, { correctedQuery: evt.corrected_query })
              );
            }
          },
          onToken: (text) => {
            if (!firstToken) {
              firstToken = true;
              setLoading(false);
              setStreaming(true);
            }
            setMessages((prev) =>
              patch(prev, assistantIndex, (m) => ({ content: m.content + text }))
            );
          },
          onDone: (evt) => {
            setMessages((prev) =>
              patch(prev, assistantIndex, {
                sources: evt.sources || [],
                confidence: evt.confidence,
                streaming: false,
              })
            );
            setStreaming(false);
            setLoading(false);
            onTurnComplete?.(); // refresh session titles / counts
          },
          onError: (detail) => {
            setError(detail);
            setMessages((prev) =>
              patch(prev, assistantIndex, {
                content: `⚠️ ${detail}`,
                isError: true,
                streaming: false,
              })
            );
            setStreaming(false);
            setLoading(false);
          },
        }
      );
    } catch (e) {
      setError(e.message);
      setLoading(false);
      setStreaming(false);
    }
  }, [input, loading, streaming, messages, retrievalMode, useRerank, sessionId, onEnsureSession, onTurnComplete]);

  const onKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  };

  const clearChat = () => {
    if (messages.length === 0) return;
    if (!window.confirm("Clear this conversation from view? This won't delete the saved session.")) return;
    setMessages([]);
    setError(null);
  };

  const activeMode = MODES.find((m) => m.id === retrievalMode);

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Top bar: brand + retrieval controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-700 px-4 py-3 sm:px-6">
        <Logo size={26} withWordmark />

        <div className="flex items-center gap-2">
          {/* Retrieval mode toggle (Feature #1) */}
          <div className="flex items-center gap-1 rounded-xl bg-base-950 p-1" title={activeMode?.hint}>
            {MODES.map((m) => (
              <button
                key={m.id}
                onClick={() => setRetrievalMode(m.id)}
                title={m.hint}
                className={`rounded-lg px-2.5 py-1 text-[11px] font-medium transition ${
                  retrievalMode === m.id
                    ? "bg-accent text-white shadow"
                    : "text-gray-400 hover:text-gray-200"
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>

          {/* Rerank toggle (Feature #2) */}
          <button
            onClick={() => setUseRerank((v) => !v)}
            title="Cross-encoder reranking of retrieved candidates"
            className={`flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-[11px] font-medium transition ${
              useRerank
                ? "border-accent/50 bg-accent/15 text-accent-soft"
                : "border-base-700 text-gray-500 hover:text-gray-300"
            }`}
          >
            <Layers className="h-3.5 w-3.5" />
            Rerank
          </button>

          <button
            onClick={clearChat}
            disabled={messages.length === 0}
            className="flex items-center gap-1.5 rounded-xl border border-base-700 px-2.5 py-1.5 text-xs text-gray-400 transition hover:border-base-600 hover:text-gray-200 disabled:opacity-40"
          >
            <Trash2 className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Clear</span>
          </button>
        </div>
      </div>

      {/* Message list */}
      <div ref={scrollRef} className="flex-1 space-y-5 overflow-y-auto px-4 py-6 sm:px-6">
        {messages.length === 0 && !loading && <EmptyState health={health} />}

        {messages.map((m, i) => (
          <MessageBubble
            key={i}
            role={m.role}
            content={m.content}
            sources={m.sources}
            confidence={m.confidence}
            isError={m.isError}
            streaming={m.streaming}
            correctedQuery={m.correctedQuery}
            sessionId={sessionId}
            question={m.role === "assistant" ? messages[i - 1]?.content : null}
          />
        ))}

        {loading && <LoadingSkeleton />}
      </div>

      {/* Input bar */}
      <div className="border-t border-base-700 bg-base-800/60 p-3 sm:p-4">
        {error && <p className="mb-2 px-1 text-xs text-red-600">{error}</p>}
        <div className="flex items-end gap-2 rounded-2xl border border-base-700 bg-base-950 p-2 transition focus-within:border-accent/60 focus-within:ring-1 focus-within:ring-accent/30">
          <textarea
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
            placeholder="Ask something about your documents…"
            className="max-h-32 flex-1 resize-none bg-transparent px-2 py-1.5 text-sm text-gray-100 placeholder-gray-500 outline-none"
          />
          <button
            onClick={send}
            disabled={loading || streaming || !input.trim()}
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-accent text-white transition hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40"
            aria-label="Send"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
        <p className="mt-1.5 px-1 text-[11px] text-gray-600">
          Enter to send · Shift+Enter for a new line · Mode: {activeMode?.label}
          {useRerank ? " + rerank" : ""}
        </p>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
// Immutable update helper for one message by index. `update` may be an object
// or a function (prevMessage) => partial.
function patch(list, index, update) {
  return list.map((m, i) => {
    if (i !== index) return m;
    const delta = typeof update === "function" ? update(m) : update;
    return { ...m, ...delta };
  });
}

function EmptyState({ health }) {
  const hasDocs = (health?.total_chunks ?? 0) > 0;
  return (
    <div className="mx-auto mt-20 max-w-md text-center">
      <div className="mx-auto mb-5 flex h-20 w-20 items-center justify-center rounded-3xl bg-base-800 ring-1 ring-base-700">
        <Logo size={46} />
      </div>
      <h3 className="font-display text-lg font-semibold text-gray-900">Ask your documents anything</h3>
      <p className="mt-2 text-sm leading-relaxed text-gray-400">
        {hasDocs
          ? "Hybrid retrieval + cross-encoder reranking surface the most relevant passages, then the answer streams in with cited sources."
          : "No documents indexed yet. Open Documents in the rail to upload a PDF, Markdown, or TXT file."}
      </p>
    </div>
  );
}

function LoadingSkeleton() {
  return (
    <div className="flex animate-fade-in items-start gap-3">
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-base-700">
        <Bot className="h-4 w-4 text-accent-soft" />
      </div>
      <div className="w-full max-w-xl space-y-2 rounded-2xl rounded-tl-sm border border-base-700 bg-base-800 p-4">
        <div className="h-3 w-3/4 animate-pulse-soft rounded bg-base-600" />
        <div className="h-3 w-full animate-pulse-soft rounded bg-base-600" />
        <div className="h-3 w-1/2 animate-pulse-soft rounded bg-base-600" />
      </div>
    </div>
  );
}
