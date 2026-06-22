"""
main.py
=======
FastAPI application exposing the KORA API.

Route groups:
  Chat        POST /chat, POST /chat/stream (SSE)
  Documents   POST /upload, POST /reingest, GET /documents, DELETE /documents/{name}
  Sessions    GET/POST /sessions, DELETE /sessions/{id}, GET /sessions/{id}/messages
  Feedback    POST /feedback
  System      POST /evaluate, GET /health

CORS is configured so the Vite React frontend (localhost:5173) can call the API
on localhost:8000.

Run:
    uvicorn main:app --reload --port 8000
"""

from __future__ import annotations

import os
import json
import shutil
from typing import List, Optional, Dict, Any

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import rag_pipeline
from rag_pipeline import (
    DOCS_PATH,
    DEFAULT_CHUNK_STRATEGY,
    LLM_PROVIDER,
    GROQ_API_KEY,
    GROQ_MODEL,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    HF_API_KEY,
    HF_MODEL,
    answer_query,
    prepare_sources,
    stream_answer,
    get_collection,
    _confidence_from_sources,
)
import ingest
import evaluate as evaluator
import database as db
import retrieval

app = FastAPI(title="KORA API", version="2.0.0")

# Initialize the SQLite schema (sessions / messages / feedback) on startup.
db.init_db()

# Built frontend (created by the Docker build); served at "/" in production.
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


@app.on_event("startup")
def _seed_index() -> None:
    """
    On a fresh (ephemeral) deploy the vector store is empty. If there are docs
    in /docs (the bundled sample, at minimum), ingest them so the app works the
    moment someone opens it. Best-effort: never block startup on failure.
    """
    try:
        if get_collection().count() == 0 and os.path.isdir(DOCS_PATH):
            has_docs = any(
                f.lower().endswith((".pdf", ".md", ".markdown", ".txt"))
                for f in os.listdir(DOCS_PATH)
            )
            if has_docs:
                ingest.ingest(strategy=DEFAULT_CHUNK_STRATEGY, docs_path=DOCS_PATH, reset=True)
                retrieval.invalidate_cache()
    except Exception:
        pass

# --------------------------------------------------------------------------- #
# CORS — let the React dev server talk to us.
# --------------------------------------------------------------------------- #
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SUPPORTED_EXTS = (".pdf", ".md", ".markdown", ".txt")


# --------------------------------------------------------------------------- #
# Request/response models
# --------------------------------------------------------------------------- #
class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    question: str
    chat_history: Optional[List[ChatMessage]] = None
    # New: retrieval controls (Features #1/#2). Defaults preserve old behavior
    # but upgraded to hybrid + rerank.
    mode: str = "hybrid"            # "semantic" | "bm25" | "hybrid"
    use_rerank: bool = True
    session_id: Optional[str] = None  # if set, persist the turn to this session


class SessionCreate(BaseModel):
    title: Optional[str] = None


class FeedbackRequest(BaseModel):
    question: str
    answer: str
    feedback: str                  # "helpful" | "not_helpful"
    session_id: Optional[str] = None


VALID_MODES = {"semantic", "bm25", "hybrid"}


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@app.get("/health")
def health() -> Dict[str, Any]:
    """
    Liveness + readiness signal for the UI's status indicator.

    Reports how many docs are indexed and whether the selected provider's key is
    configured. Wrapped in try/except so the frontend always gets a JSON body,
    even if Chroma isn't initialized yet.
    """
    try:
        collection = get_collection()
        total_chunks = collection.count()
        files = _list_indexed_files(collection)
    except Exception as e:
        return {
            "status": "degraded",
            "docs_loaded": 0,
            "total_chunks": 0,
            "model_status": "unknown",
            "detail": f"vector store error: {e}",
        }

    # Report readiness based on the *selected* provider's key.
    provider_key = {
        "groq": GROQ_API_KEY,
        "gemini": GEMINI_API_KEY,
        "huggingface": HF_API_KEY,
    }.get(LLM_PROVIDER, "")
    provider_model = {
        "groq": GROQ_MODEL,
        "gemini": GEMINI_MODEL,
        "huggingface": HF_MODEL,
    }.get(LLM_PROVIDER, "unknown")

    model_status = "ready" if provider_key else "missing_api_key"
    return {
        "status": "ok",
        "docs_loaded": len(files),
        "total_chunks": total_chunks,
        "provider": LLM_PROVIDER,
        "model": provider_model,
        "model_status": model_status,
    }


@app.post("/chat")
def chat(req: ChatRequest) -> Dict[str, Any]:
    """
    Answer a question (non-streaming) using hybrid retrieval + reranking + the
    configured LLM provider. Persists the turn if a session_id is supplied.
    """
    if not req.question or not req.question.strip():
        raise HTTPException(status_code=400, detail="Question must not be empty.")
    if req.mode not in VALID_MODES:
        raise HTTPException(status_code=400, detail=f"mode must be one of {sorted(VALID_MODES)}")

    history = [m.dict() for m in req.chat_history] if req.chat_history else None
    try:
        result = answer_query(
            req.question,
            chat_history=history,
            mode=req.mode,
            use_rerank=req.use_rerank,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {e}")

    _persist_turn(req.session_id, req.question, result)
    return result


@app.post("/chat/stream")
def chat_stream(req: ChatRequest):
    """
    Streaming chat (Feature #5) via Server-Sent Events.

    Event protocol (each line: `data: <json>\\n\\n`):
      {"type": "meta",  "corrected_query": ..., "mode": ...}  # before first token
      {"type": "token", "content": "..."}                      # repeated
      {"type": "done",  "sources": [...], "confidence": ...}   # sources after stream
      {"type": "error", "detail": "..."}                       # on failure

    The frontend shows a loading state only until the first `token`, then renders
    text live; sources are attached on `done`.
    """
    if not req.question or not req.question.strip():
        raise HTTPException(status_code=400, detail="Question must not be empty.")
    if req.mode not in VALID_MODES:
        raise HTTPException(status_code=400, detail=f"mode must be one of {sorted(VALID_MODES)}")

    history = [m.dict() for m in req.chat_history] if req.chat_history else None

    def event_stream():
        def sse(payload: Dict[str, Any]) -> str:
            return f"data: {json.dumps(payload)}\n\n"

        try:
            prep = prepare_sources(req.question, mode=req.mode, top_k=rag_pipeline.TOP_K_RESULTS,
                                   use_rerank=req.use_rerank)
        except Exception as e:
            yield sse({"type": "error", "detail": f"Retrieval failed: {e}"})
            return

        sources = prep["sources"]
        # Tell the client the corrected query up front (drives "Searching for: ...").
        yield sse({"type": "meta", "corrected_query": prep["corrected_query"],
                   "query_corrected": prep["query_corrected"], "mode": req.mode})

        if not sources:
            msg = ("I couldn't find anything in the indexed documents. Upload some "
                   "files and run ingestion first, then ask again.")
            yield sse({"type": "token", "content": msg})
            yield sse({"type": "done", "sources": [], "confidence": 0.0})
            _persist_turn(req.session_id, req.question,
                          {"answer": msg, "sources": [], "confidence": 0.0})
            return

        collected = []
        for piece in stream_answer(prep["search_query"], sources, history):
            if isinstance(piece, dict) and "error" in piece:
                yield sse({"type": "error", "detail": piece["error"]})
                return
            collected.append(piece)
            yield sse({"type": "token", "content": piece})

        answer = "".join(collected).strip()
        confidence = _confidence_from_sources(sources)
        yield sse({"type": "done", "sources": sources, "confidence": confidence})
        _persist_turn(req.session_id, req.question,
                      {"answer": answer, "sources": sources, "confidence": confidence})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/upload")
async def upload(
    file: UploadFile = File(...),
    strategy: str = Form(DEFAULT_CHUNK_STRATEGY),
) -> Dict[str, Any]:
    """
    Save an uploaded file into /docs, then re-ingest with the chosen strategy.

    Re-ingesting rebuilds the whole index so the strategy stays consistent across
    every chunk (mixing strategies would skew retrieval + evaluation).
    """
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in SUPPORTED_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(SUPPORTED_EXTS)}",
        )

    if strategy not in ingest.CHUNKERS:
        raise HTTPException(status_code=400, detail=f"Unknown strategy '{strategy}'.")

    os.makedirs(DOCS_PATH, exist_ok=True)
    dest = os.path.join(DOCS_PATH, os.path.basename(file.filename))

    try:
        with open(dest, "wb") as out:
            shutil.copyfileobj(file.file, out)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {e}")
    finally:
        await file.close()

    try:
        summary = ingest.ingest(strategy=strategy, docs_path=DOCS_PATH, reset=True)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {e}")

    retrieval.invalidate_cache()  # corpus changed -> rebuild BM25 next query
    return {
        "status": "ok",
        "filename": os.path.basename(dest),
        "strategy": strategy,
        "chunks_created": summary["chunks_created"],
        "docs_loaded": summary["docs_loaded"],
    }


@app.post("/reingest")
def reingest(strategy: str = Form(DEFAULT_CHUNK_STRATEGY)) -> Dict[str, Any]:
    """Re-run ingestion over the existing /docs folder with a chosen strategy."""
    if strategy not in ingest.CHUNKERS:
        raise HTTPException(status_code=400, detail=f"Unknown strategy '{strategy}'.")
    try:
        summary = ingest.ingest(strategy=strategy, docs_path=DOCS_PATH, reset=True)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {e}")
    retrieval.invalidate_cache()
    return {"status": "ok", **summary}


@app.delete("/documents/{filename}")
def delete_document(filename: str) -> Dict[str, Any]:
    """
    Delete a document (Feature #6): remove its file from /docs AND its vectors
    from ChromaDB, then return the updated document list.
    """
    safe_name = os.path.basename(filename)  # prevent path traversal

    collection = get_collection()
    # Remove all chunks whose metadata points at this source file.
    try:
        collection.delete(where={"source_file": safe_name})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete vectors: {e}")

    # Remove the underlying file if present (best-effort).
    path = os.path.join(DOCS_PATH, safe_name)
    if os.path.isfile(path):
        try:
            os.remove(path)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Vectors removed, but file delete failed: {e}")

    retrieval.invalidate_cache()
    files = _list_indexed_files(collection)
    return {"status": "ok", "deleted": safe_name, "files": files, "total_chunks": collection.count()}


@app.get("/documents")
def documents() -> Dict[str, Any]:
    """List indexed files with per-file chunk counts and the grand total."""
    try:
        collection = get_collection()
        files = _list_indexed_files(collection)
        total = collection.count()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Vector store error: {e}")

    return {"files": files, "total_chunks": total}


@app.post("/evaluate")
def run_evaluation() -> Dict[str, Any]:
    """Run the automated retrieval + faithfulness evaluation."""
    try:
        collection = get_collection()
        if collection.count() == 0:
            raise HTTPException(
                status_code=400,
                detail="Nothing indexed yet. Upload documents and ingest before evaluating.",
            )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Vector store error: {e}")

    try:
        report = evaluator.evaluate()
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Evaluation failed: {e}")

    return report


# --------------------------------------------------------------------------- #
# Sessions (Feature #4)
# --------------------------------------------------------------------------- #
@app.get("/sessions")
def list_sessions() -> Dict[str, Any]:
    """All chat sessions, most-recently-updated first."""
    return {"sessions": db.list_sessions()}


@app.post("/sessions")
def create_session(req: SessionCreate) -> Dict[str, Any]:
    """Create a new (empty) session. Title auto-fills from the first question."""
    return db.create_session(req.title or "New Chat")


@app.delete("/sessions/{session_id}")
def delete_session(session_id: str) -> Dict[str, Any]:
    """Delete a session and cascade-delete its messages."""
    ok = db.delete_session(session_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Session not found.")
    return {"status": "ok", "deleted": session_id}


@app.get("/sessions/{session_id}/messages")
def get_session_messages(session_id: str) -> Dict[str, Any]:
    """Full message history for a session (drives history-persists-on-refresh)."""
    if not db.session_exists(session_id):
        raise HTTPException(status_code=404, detail="Session not found.")
    return {"session_id": session_id, "messages": db.get_messages(session_id)}


# --------------------------------------------------------------------------- #
# Feedback (Feature #7)
# --------------------------------------------------------------------------- #
@app.post("/feedback")
def submit_feedback(req: FeedbackRequest) -> Dict[str, Any]:
    """Store a 👍/👎 rating for one answer."""
    try:
        rec = db.add_feedback(req.question, req.answer, req.feedback, req.session_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"status": "ok", **rec}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _persist_turn(session_id: Optional[str], question: str, result: Dict[str, Any]) -> None:
    """
    Persist a user question + assistant answer to a session, if one is given.

    Best-effort: a DB hiccup must never break the chat response, so failures are
    swallowed (the answer still reaches the user).
    """
    if not session_id:
        return
    try:
        if not db.session_exists(session_id):
            return
        db.add_message(session_id, "user", question)
        db.add_message(session_id, "assistant", result.get("answer", ""),
                       sources=result.get("sources", []))
    except Exception:
        pass


def _list_indexed_files(collection) -> List[Dict[str, Any]]:
    """
    Aggregate per-file chunk counts from collection metadata.

    Chroma has no GROUP BY, so we pull metadatas and tally in Python. Fine for
    the corpus sizes this demo targets.
    """
    if collection.count() == 0:
        return []
    data = collection.get(include=["metadatas"])
    counts: Dict[str, int] = {}
    strategy: Dict[str, str] = {}
    for meta in data.get("metadatas", []):
        fname = meta.get("source_file", "unknown")
        counts[fname] = counts.get(fname, 0) + 1
        strategy[fname] = meta.get("chunk_strategy", "?")
    return [
        {"filename": f, "chunk_count": c, "strategy": strategy.get(f, "?")}
        for f, c in sorted(counts.items())
    ]


# --------------------------------------------------------------------------- #
# Static frontend (production). Mounted LAST so all API routes above take
# precedence; unmatched paths fall through to the SPA (index.html + assets).
# In local dev there's no ./static dir, so we expose a tiny info route instead.
# --------------------------------------------------------------------------- #
if os.path.isdir(STATIC_DIR):
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="spa")
else:
    @app.get("/")
    def root() -> Dict[str, str]:
        return {"service": "KORA API", "docs": "/docs", "health": "/health"}
