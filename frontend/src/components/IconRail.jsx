import { useState } from "react";
import { Menu, PenSquare, MessagesSquare, FolderOpen, BarChart3 } from "lucide-react";
import Logo from "./Logo";

/**
 * IconRail — collapsible navigation rail.
 *
 * Collapsed (default): a slim icon-only strip.
 * Expanded (hamburger): widens to show icon + label for each item.
 *
 * Props:
 *   active     : open drawer id | null
 *   onToggle(id), onNewChat()
 */
export default function IconRail({ active, onToggle, onNewChat }) {
  const [expanded, setExpanded] = useState(false);

  return (
    <nav
      className={`z-20 flex shrink-0 flex-col gap-1 border-r border-base-700 bg-base-950 py-3 transition-[width] duration-200 ${
        expanded ? "w-56 px-3" : "w-16 items-center px-0"
      }`}
    >
      {/* Hamburger + brand (wordmark only when expanded) */}
      <div className={`mb-2 flex items-center ${expanded ? "justify-between" : "justify-center"}`}>
        {expanded && <Logo size={26} withWordmark tagline={false} />}
        <button
          onClick={() => setExpanded((v) => !v)}
          title={expanded ? "Collapse" : "Expand menu"}
          aria-label="Toggle menu"
          className="flex h-10 w-10 items-center justify-center rounded-xl text-gray-400 transition hover:bg-base-800 hover:text-gray-100"
        >
          <Menu className="h-[18px] w-[18px]" />
        </button>
      </div>

      <RailButton label="New Chat" icon={PenSquare} onClick={onNewChat} expanded={expanded} accent />
      <div className={`my-1 h-px bg-base-700 ${expanded ? "w-full" : "w-7 self-center"}`} />

      <RailButton
        label="Conversations"
        icon={MessagesSquare}
        active={active === "conversations"}
        onClick={() => onToggle("conversations")}
        expanded={expanded}
      />
      <RailButton
        label="Documents"
        icon={FolderOpen}
        active={active === "documents"}
        onClick={() => onToggle("documents")}
        expanded={expanded}
      />
      <RailButton
        label="Evaluation"
        icon={BarChart3}
        active={active === "eval"}
        onClick={() => onToggle("eval")}
        expanded={expanded}
      />
    </nav>
  );
}

function RailButton({ label, icon: Icon, onClick, active, accent, expanded }) {
  const base = "group flex items-center rounded-xl transition";
  const shape = expanded ? "h-11 w-full gap-3 px-3" : "h-11 w-11 justify-center";
  const tone = accent
    ? "bg-accent text-white hover:bg-accent-hover"
    : active
    ? "bg-accent/15 text-accent-soft ring-1 ring-accent/40"
    : "text-gray-400 hover:bg-base-800 hover:text-gray-100";

  return (
    <button
      onClick={onClick}
      title={expanded ? undefined : label}
      aria-label={label}
      className={`${base} ${shape} ${tone}`}
    >
      <Icon className="h-[18px] w-[18px] shrink-0" />
      {expanded && <span className="flex-1 text-left text-sm font-medium">{label}</span>}
    </button>
  );
}
