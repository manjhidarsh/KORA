import { useState, useRef } from "react";
import { UploadCloud, FileText, RefreshCw, Loader2, CheckCircle2, XCircle, Trash2 } from "lucide-react";
import { api } from "../api";

const ACCEPTED = [".pdf", ".md", ".markdown", ".txt"];

/**
 * UploadPanel — drag-and-drop upload + indexed-document list + re-ingest.
 *
 * Props:
 *   docs      : { files: [{filename, chunk_count, strategy}], total_chunks }
 *   strategy  : currently selected chunking strategy (from App)
 *   onChanged : callback to refresh health/documents after a mutation
 */
export default function UploadPanel({ docs, strategy, onChanged }) {
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState(null); // {type: 'ok'|'err', msg}
  const inputRef = useRef(null);

  const validate = (file) => {
    const name = (file?.name || "").toLowerCase();
    return ACCEPTED.some((ext) => name.endsWith(ext));
  };

  const handleFile = async (file) => {
    if (!file) return;
    if (!validate(file)) {
      setStatus({ type: "err", msg: `Unsupported type. Use: ${ACCEPTED.join(", ")}` });
      return;
    }

    setBusy(true);
    setStatus({ type: "info", msg: `Uploading & indexing “${file.name}”…` });
    try {
      const res = await api.upload(file, strategy);
      setStatus({
        type: "ok",
        msg: `Indexed “${res.filename}” → ${res.chunks_created} chunks (${res.strategy}).`,
      });
      onChanged?.();
    } catch (e) {
      setStatus({ type: "err", msg: e.message });
    } finally {
      setBusy(false);
    }
  };

  const onDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    handleFile(file);
  };

  const removeFile = async (filename) => {
    // Confirmation dialog before destructive delete (Feature #6).
    if (!window.confirm(`Delete "${filename}"? This removes the file and its vectors from the index.`))
      return;
    setBusy(true);
    setStatus({ type: "info", msg: `Deleting "${filename}"…` });
    try {
      await api.deleteDocument(filename);
      setStatus({ type: "ok", msg: `Deleted "${filename}".` });
      onChanged?.();
    } catch (e) {
      setStatus({ type: "err", msg: e.message });
    } finally {
      setBusy(false);
    }
  };

  const reingest = async () => {
    setBusy(true);
    setStatus({ type: "info", msg: `Re-ingesting all docs with “${strategy}”…` });
    try {
      const res = await api.reingest(strategy);
      setStatus({
        type: "ok",
        msg: `Re-ingested ${res.docs_loaded} docs → ${res.chunks_created} chunks.`,
      });
      onChanged?.();
    } catch (e) {
      setStatus({ type: "err", msg: e.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rounded-2xl border border-base-700 bg-base-900/50 p-4">
      <h2 className="mb-3 font-display text-sm font-semibold text-gray-900">Upload</h2>

      {/* Drop zone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        onClick={() => !busy && inputRef.current?.click()}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-3 py-5 text-center transition ${
          dragging
            ? "border-accent bg-accent/10"
            : "border-base-600 hover:border-accent/50 hover:bg-base-700/40"
        } ${busy ? "pointer-events-none opacity-60" : ""}`}
      >
        {busy ? (
          <Loader2 className="mb-1.5 h-5 w-5 animate-spin text-accent-soft" />
        ) : (
          <UploadCloud className="mb-1.5 h-5 w-5 text-accent-soft" />
        )}
        <p className="text-xs font-medium text-gray-200">
          Drop a file or click to browse
        </p>
        <p className="mt-0.5 text-[11px] text-gray-500">PDF · MD · TXT</p>
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPTED.join(",")}
          className="hidden"
          onChange={(e) => handleFile(e.target.files?.[0])}
        />
      </div>

      {/* Status line */}
      {status && (
        <div
          className={`mt-2.5 flex items-start gap-1.5 text-[11px] leading-relaxed ${
            status.type === "err"
              ? "text-red-600"
              : status.type === "ok"
              ? "text-green-600"
              : "text-gray-400"
          }`}
        >
          {status.type === "ok" && <CheckCircle2 className="mt-px h-3.5 w-3.5 shrink-0" />}
          {status.type === "err" && <XCircle className="mt-px h-3.5 w-3.5 shrink-0" />}
          <span>{status.msg}</span>
        </div>
      )}

      {/* Indexed file list */}
      <div className="mt-4">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-[11px] font-medium uppercase tracking-wide text-gray-500">
            Indexed ({docs.total_chunks} chunks)
          </span>
          <button
            onClick={reingest}
            disabled={busy || docs.files.length === 0}
            className="flex items-center gap-1 rounded-md border border-base-700 px-2 py-1 text-[11px] text-gray-300 transition hover:border-base-600 hover:text-gray-900 disabled:opacity-40"
            title="Rebuild the index with the selected strategy"
          >
            <RefreshCw className="h-3 w-3" />
            Re-ingest
          </button>
        </div>

        {docs.files.length === 0 ? (
          <p className="text-[11px] text-gray-500">No documents indexed yet.</p>
        ) : (
          <ul className="space-y-1.5">
            {docs.files.map((f) => (
              <li
                key={f.filename}
                className="group flex items-center justify-between gap-2 rounded-lg bg-base-900/60 px-2.5 py-1.5"
              >
                <div className="flex min-w-0 items-center gap-1.5">
                  <FileText className="h-3.5 w-3.5 shrink-0 text-accent-soft" />
                  <span className="truncate text-xs text-gray-200">{f.filename}</span>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <span className="rounded bg-base-700 px-1.5 py-0.5 text-[10px] text-gray-300">
                    {f.chunk_count}
                  </span>
                  <button
                    onClick={() => removeFile(f.filename)}
                    disabled={busy}
                    className="rounded p-1 text-gray-500 opacity-0 transition hover:bg-base-700 hover:text-red-600 group-hover:opacity-100 disabled:opacity-40"
                    aria-label={`Delete ${f.filename}`}
                    title="Delete document"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
