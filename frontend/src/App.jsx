import { useState, useEffect, useCallback } from "react";
import { MessagesSquare, FolderOpen, BarChart3 } from "lucide-react";
import { api } from "./api";
import { STRATEGIES } from "./strategies";
import IconRail from "./components/IconRail";
import Drawer from "./components/Drawer";
import ChatWindow from "./components/ChatWindow";
import UploadPanel from "./components/UploadPanel";
import EvalPanel from "./components/EvalPanel";
import SessionSidebar from "./components/SessionSidebar";

/**
 * App — KORA shell.
 *
 * Layout: a slim icon rail + a full-bleed chat. Conversations, Documents, and
 * Evaluation live in slide-over drawers (opened from the rail) so the main view
 * stays focused on the conversation.
 */
export default function App() {
  const [health, setHealth] = useState(null);
  const [docs, setDocs] = useState({ files: [], total_chunks: 0 });
  const [strategy, setStrategy] = useState("sentence");

  const [sessions, setSessions] = useState([]);
  const [activeSession, setActiveSession] = useState(null);

  const [retrievalMode, setRetrievalMode] = useState("hybrid");
  const [useRerank, setUseRerank] = useState(true);

  const [drawer, setDrawer] = useState(null); // "conversations" | "documents" | "eval" | null

  const refreshStatus = useCallback(async () => {
    try {
      const [h, d] = await Promise.all([api.health(), api.documents()]);
      setHealth(h);
      setDocs(d);
    } catch {
      setHealth(null);
    }
  }, []);

  const refreshSessions = useCallback(async () => {
    try {
      const { sessions: list } = await api.listSessions();
      setSessions(list);
      return list;
    } catch {
      return [];
    }
  }, []);

  useEffect(() => {
    refreshStatus();
    const id = setInterval(refreshStatus, 15000);
    return () => clearInterval(id);
  }, [refreshStatus]);

  // Load sessions on mount. Select the most recent if any; otherwise leave the
  // workspace empty (no auto-created chat) until the user starts one.
  useEffect(() => {
    (async () => {
      const list = await refreshSessions();
      setActiveSession(list.length > 0 ? list[0].id : null);
    })();
  }, [refreshSessions]);

  const toggleDrawer = (id) => setDrawer((cur) => (cur === id ? null : id));

  const handleNewChat = async () => {
    const s = await api.createSession();
    setSessions((prev) => [s, ...prev]);
    setActiveSession(s.id);
    setDrawer(null);
  };

  // Lazily create a session the moment one is actually needed (first send into
  // an empty workspace). Returns the session id to use for that turn.
  const ensureSession = useCallback(async () => {
    if (activeSession) return activeSession;
    const s = await api.createSession();
    setSessions((prev) => [s, ...prev]);
    setActiveSession(s.id);
    return s.id;
  }, [activeSession]);

  const handleSelectSession = (id) => {
    setActiveSession(id);
    setDrawer(null);
  };

  const handleDeleteSession = async (id) => {
    if (!window.confirm("Delete this conversation? This cannot be undone.")) return;
    await api.deleteSession(id);
    const remaining = sessions.filter((s) => s.id !== id);
    setSessions(remaining);
    // If the open chat was deleted, fall back to the next one — or empty.
    if (activeSession === id) setActiveSession(remaining.length > 0 ? remaining[0].id : null);
  };

  return (
    <div className="flex h-screen overflow-hidden bg-base-900 text-gray-100">
      <IconRail active={drawer} onToggle={toggleDrawer} onNewChat={handleNewChat} />

      <main className="flex min-h-0 flex-1 flex-col">
        <ChatWindow
          health={health}
          sessionId={activeSession}
          onEnsureSession={ensureSession}
          retrievalMode={retrievalMode}
          setRetrievalMode={setRetrievalMode}
          useRerank={useRerank}
          setUseRerank={setUseRerank}
          onTurnComplete={refreshSessions}
        />
      </main>

      {/* ----------------------------- Drawers ------------------------------- */}
      <Drawer
        open={drawer === "conversations"}
        onClose={() => setDrawer(null)}
        side="left"
        title="Conversations"
        icon={MessagesSquare}
        width="w-72"
      >
        <SessionSidebar
          sessions={sessions}
          activeId={activeSession}
          onSelect={handleSelectSession}
          onNew={handleNewChat}
          onDelete={handleDeleteSession}
        />
      </Drawer>

      <Drawer
        open={drawer === "documents"}
        onClose={() => setDrawer(null)}
        title="Documents"
        icon={FolderOpen}
        width="w-[24rem]"
      >
        <div className="space-y-5">
          <UploadPanel docs={docs} strategy={strategy} onChanged={refreshStatus} />
          <StrategySelector strategy={strategy} setStrategy={setStrategy} />
        </div>
      </Drawer>

      <Drawer
        open={drawer === "eval"}
        onClose={() => setDrawer(null)}
        title="Evaluation"
        icon={BarChart3}
        width="w-[24rem]"
      >
        <EvalPanel />
      </Drawer>
    </div>
  );
}

/* -------------------------------------------------------------------------- */

function StrategySelector({ strategy, setStrategy }) {
  const active = STRATEGIES.find((s) => s.id === strategy);
  return (
    <section className="rounded-2xl border border-base-700 bg-base-900/50 p-4">
      <h2 className="mb-3 font-display text-sm font-semibold text-gray-900">Chunking Strategy</h2>
      <div className="grid grid-cols-3 gap-1.5 rounded-xl bg-base-950 p-1">
        {STRATEGIES.map((s) => (
          <button
            key={s.id}
            onClick={() => setStrategy(s.id)}
            className={`rounded-lg px-2 py-1.5 text-xs font-medium transition ${
              strategy === s.id
                ? "bg-accent text-white shadow"
                : "text-gray-400 hover:text-gray-200"
            }`}
          >
            {s.label}
          </button>
        ))}
      </div>
      <p className="mt-2.5 text-xs leading-relaxed text-gray-400">{active?.blurb}</p>
    </section>
  );
}
