import { useEffect } from "react";
import { X } from "lucide-react";

/**
 * Drawer — reusable slide-over panel. Used to move Documents, Evaluation, and
 * Conversations OUT of the main view (declutter), surfacing them on demand.
 *
 * Props:
 *   open, onClose
 *   side  : "right" (default) | "left"
 *   title, icon (lucide component)
 *   width : Tailwind width class (default w-[22rem])
 */
export default function Drawer({ open, onClose, side = "right", title, icon: Icon, width = "w-[22rem]", children }) {
  // Close on Escape.
  useEffect(() => {
    if (!open) return;
    const onKey = (e) => e.key === "Escape" && onClose?.();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const slide = side === "right" ? "right-0 animate-slide-in-right border-l" : "left-0 animate-slide-in-left border-r";

  return (
    <div className="fixed inset-0 z-40">
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/60 backdrop-blur-[2px]" onClick={onClose} />

      {/* Panel */}
      <div
        className={`absolute top-0 ${slide} flex h-full ${width} max-w-[90vw] flex-col border-base-700 bg-base-800 shadow-2xl`}
      >
        <div className="flex items-center justify-between border-b border-base-700 px-4 py-3">
          <div className="flex items-center gap-2 font-display text-sm font-semibold text-gray-900">
            {Icon && <Icon className="h-4 w-4 text-accent-soft" />}
            {title}
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-gray-400 transition hover:bg-base-700 hover:text-gray-900"
            aria-label="Close"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4">{children}</div>
      </div>
    </div>
  );
}
