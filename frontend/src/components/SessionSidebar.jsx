import { Plus, MessageSquare, Trash2 } from "lucide-react";

/**
 * SessionSidebar — conversation list (rendered inside the Conversations drawer).
 *
 * Props:
 *   sessions  : [{ id, title, updated_at, message_count }]
 *   activeId  : currently open session id
 *   onSelect(id), onNew(), onDelete(id)
 */
export default function SessionSidebar({ sessions, activeId, onSelect, onNew, onDelete }) {
  return (
    <div className="flex h-full flex-col">
      <button
        onClick={onNew}
        className="mb-3 flex w-full items-center justify-center gap-2 rounded-xl bg-accent px-3 py-2 text-sm font-medium text-white transition hover:bg-accent-hover"
      >
        <Plus className="h-4 w-4" />
        New Chat
      </button>

      <div className="-mr-1 flex-1 space-y-1 overflow-y-auto pr-1">
        {sessions.length === 0 && (
          <p className="px-2 py-6 text-center text-xs text-gray-600">No conversations yet.</p>
        )}

        {sessions.map((s) => {
          const active = s.id === activeId;
          return (
            <div
              key={s.id}
              onClick={() => onSelect(s.id)}
              className={`group flex cursor-pointer items-center gap-2.5 rounded-xl px-2.5 py-2 text-sm transition ${
                active
                  ? "bg-accent/15 text-gray-900 ring-1 ring-accent/30"
                  : "text-gray-400 hover:bg-base-700/60 hover:text-gray-200"
              }`}
            >
              <MessageSquare className={`h-4 w-4 shrink-0 ${active ? "text-accent-soft" : "text-gray-500"}`} />
              <div className="min-w-0 flex-1">
                <p className="truncate">{s.title}</p>
                <p className="font-mono text-[10px] text-gray-600">
                  {formatDate(s.updated_at)} · {s.message_count} msg
                </p>
              </div>
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  onDelete(s.id);
                }}
                className="shrink-0 rounded-lg p-1 text-gray-500 opacity-0 transition hover:bg-base-600 hover:text-red-600 group-hover:opacity-100"
                aria-label="Delete session"
                title="Delete conversation"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function formatDate(iso) {
  if (!iso) return "";
  try {
    const d = new Date(iso + (iso.endsWith("Z") ? "" : "Z"));
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  } catch {
    return "";
  }
}
