// Thin API client for the FastAPI backend.
// - Dev:  Vite proxies /api -> http://localhost:8000 (see vite.config.js).
// - Prod: the built app is served BY FastAPI, so the API is same-origin (root).
const BASE = import.meta.env.DEV ? "/api" : "";

async function handle(res) {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch {
      /* non-JSON error body */
    }
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  health: () => fetch(`${BASE}/health`).then(handle),

  documents: () => fetch(`${BASE}/documents`).then(handle),

  upload: (file, strategy) => {
    const form = new FormData();
    form.append("file", file);
    form.append("strategy", strategy);
    return fetch(`${BASE}/upload`, { method: "POST", body: form }).then(handle);
  },

  reingest: (strategy) => {
    const form = new FormData();
    form.append("strategy", strategy);
    return fetch(`${BASE}/reingest`, { method: "POST", body: form }).then(handle);
  },

  deleteDocument: (filename) =>
    fetch(`${BASE}/documents/${encodeURIComponent(filename)}`, {
      method: "DELETE",
    }).then(handle),

  evaluate: () => fetch(`${BASE}/evaluate`, { method: "POST" }).then(handle),

  // ---- Sessions (Feature #4) ----
  listSessions: () => fetch(`${BASE}/sessions`).then(handle),
  createSession: (title) =>
    fetch(`${BASE}/sessions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: title ?? null }),
    }).then(handle),
  deleteSession: (id) =>
    fetch(`${BASE}/sessions/${id}`, { method: "DELETE" }).then(handle),
  sessionMessages: (id) => fetch(`${BASE}/sessions/${id}/messages`).then(handle),

  // ---- Feedback (Feature #7) ----
  sendFeedback: (payload) =>
    fetch(`${BASE}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }).then(handle),

  /**
   * Streaming chat (Feature #5) over SSE.
   * Parses `data: {json}` events and invokes callbacks:
   *   onMeta({corrected_query, query_corrected, mode})
   *   onToken(text)
   *   onDone({sources, confidence})
   *   onError(detailString)
   */
  chatStream: async (question, chatHistory, opts = {}, callbacks = {}) => {
    const res = await fetch(`${BASE}/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        chat_history: chatHistory,
        mode: opts.mode ?? "hybrid",
        use_rerank: opts.useRerank ?? true,
        session_id: opts.sessionId ?? null,
      }),
    });

    if (!res.ok || !res.body) {
      let detail = res.statusText;
      try {
        detail = (await res.json()).detail || detail;
      } catch {
        /* ignore */
      }
      callbacks.onError?.(detail);
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    // Read the SSE stream and dispatch complete `data:` events as they arrive.
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      // SSE frames are separated by a blank line.
      const frames = buffer.split("\n\n");
      buffer = frames.pop() ?? ""; // keep the trailing partial frame

      for (const frame of frames) {
        const line = frame.split("\n").find((l) => l.startsWith("data:"));
        if (!line) continue;
        let evt;
        try {
          evt = JSON.parse(line.slice(5).trim());
        } catch {
          continue;
        }
        if (evt.type === "meta") callbacks.onMeta?.(evt);
        else if (evt.type === "token") callbacks.onToken?.(evt.content);
        else if (evt.type === "done") callbacks.onDone?.(evt);
        else if (evt.type === "error") callbacks.onError?.(evt.detail);
      }
    }
  },
};
