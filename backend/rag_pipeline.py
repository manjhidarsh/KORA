"""
rag_pipeline.py
===============
Core RAG (Retrieval-Augmented Generation) logic shared across the app.

Responsibilities:
  * Own the singletons: the local embedding model and the ChromaDB collection.
  * Retrieve the top-K most similar chunks for a question.
  * Build a grounded prompt and call Google Gemini 1.5 Flash for generation.
  * Return a structured answer with sources + similarity scores + a confidence.

Design notes:
  - Embeddings run 100% locally via sentence-transformers (all-MiniLM-L6-v2),
    so there is zero API cost and no key for the retrieval half of the pipeline.
  - Only the *generation* step uses an external API (Gemini free tier).
  - The embedding model and Chroma client are lazily instantiated and cached so
    we pay the model-load cost exactly once per process.
"""

from __future__ import annotations

import os
import functools
from typing import List, Dict, Any

from dotenv import load_dotenv

load_dotenv()

# --------------------------------------------------------------------------- #
# Configuration (env-driven, with sane defaults)
# --------------------------------------------------------------------------- #
# Resolve paths relative to this file so the app works no matter the CWD.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))

EMBED_MODEL_NAME = "all-MiniLM-L6-v2"
COLLECTION_NAME = "rag_documents"

CHROMA_PATH = os.path.join(_THIS_DIR, os.getenv("CHROMA_PATH", "./embeddings"))
DOCS_PATH = os.path.join(_THIS_DIR, os.getenv("DOCS_PATH", "./docs"))
DEFAULT_CHUNK_STRATEGY = os.getenv("CHUNK_STRATEGY", "sentence")
TOP_K_RESULTS = int(os.getenv("TOP_K_RESULTS", "5"))

# --- LLM provider selection ------------------------------------------------- #
# Which free LLM backend generates the final answer:
#   groq        -> Groq Cloud (recommended: fast, generous free tier)
#   gemini      -> Google Gemini (free tier; unavailable in some regions)
#   huggingface -> Hugging Face Inference API (free, can be rate-limited)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").lower()

# Groq (https://console.groq.com — free API key, no billing).
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_FALLBACKS = [
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "gemma2-9b-it",
]

# Gemini (https://aistudio.google.com). The 1.5 line was retired from the API.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
GEMINI_FALLBACKS = [
    "gemini-2.0-flash",
    "gemini-flash-latest",
    "gemini-2.5-flash",
    "gemini-2.0-flash-001",
]

# Hugging Face (https://huggingface.co/settings/tokens — free read token).
HF_API_KEY = os.getenv("HF_API_KEY", "")
HF_MODEL = os.getenv("HF_MODEL", "meta-llama/Llama-3.1-8B-Instruct")


# --------------------------------------------------------------------------- #
# Lazy singletons
# --------------------------------------------------------------------------- #
@functools.lru_cache(maxsize=1)
def get_embedder():
    """
    Load the sentence-transformers model once and reuse it.

    all-MiniLM-L6-v2 produces 384-dim embeddings, is ~80MB, and runs fast on
    CPU — ideal for a free, fully-local retrieval stack. We normalize embeddings
    at encode time so cosine similarity == dot product, which keeps the math
    consistent with Chroma's cosine space.
    """
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(EMBED_MODEL_NAME)


@functools.lru_cache(maxsize=1)
def get_chroma_client():
    """Persistent on-disk ChromaDB client (survives restarts)."""
    import chromadb
    from chromadb.config import Settings

    os.makedirs(CHROMA_PATH, exist_ok=True)
    # Disable anonymized telemetry — it spams the console with harmless
    # "capture() takes 1 positional argument" errors on some versions.
    return chromadb.PersistentClient(
        path=CHROMA_PATH,
        settings=Settings(anonymized_telemetry=False),
    )


def get_collection():
    """
    Get (or create) the document collection.

    We pin the distance metric to cosine via metadata so similarity scores are
    interpretable and consistent with our normalized embeddings.
    """
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def embed_texts(texts: List[str]) -> List[List[float]]:
    """Embed a batch of texts locally. Returns a list of float vectors."""
    model = get_embedder()
    vectors = model.encode(
        texts,
        normalize_embeddings=True,  # unit vectors -> clean cosine similarity
        show_progress_bar=False,
        convert_to_numpy=True,
    )
    return vectors.tolist()


# --------------------------------------------------------------------------- #
# Generation — provider-agnostic (Groq / Gemini / Hugging Face)
#
# Retrieval lives in retrieval.py (hybrid search + reranking). This module owns
# the local embedder + Chroma collection (above) and answer generation (below).
# --------------------------------------------------------------------------- #
def _build_prompt(question: str, sources: List[Dict[str, Any]], chat_history: List[Dict] | None) -> str:
    """
    Assemble a grounded prompt: numbered context blocks + the user question.

    The instruction explicitly tells the model to answer ONLY from context and
    to say when it doesn't know — this is what keeps answers faithful and is the
    lever the evaluation script measures.
    """
    context_blocks = []
    for i, s in enumerate(sources, start=1):
        loc = s["source_file"]
        page = s.get("page_number")
        if page is not None and page != -1:  # -1 is our "no page" sentinel
            loc += f" (page {page})"
        context_blocks.append(f"[{i}] Source: {loc}\n{s['text']}")
    context = "\n\n".join(context_blocks) if context_blocks else "(no context retrieved)"

    history_text = ""
    if chat_history:
        # Keep the last few turns for conversational continuity, not the whole log.
        recent = chat_history[-6:]
        lines = [f"{m.get('role', 'user')}: {m.get('content', '')}" for m in recent]
        history_text = "Conversation so far:\n" + "\n".join(lines) + "\n\n"

    return (
        "You are a helpful assistant that answers strictly from the provided context.\n"
        "Rules:\n"
        "- Use ONLY the context below. Do not invent facts.\n"
        "- If the context does not contain the answer, say you don't have enough "
        "information in the documents.\n"
        "- Be concise and cite the source numbers like [1], [2] where relevant.\n\n"
        f"{history_text}"
        f"Context:\n{context}\n\n"
        f"Question: {question}\n\n"
        "Answer:"
    )


def generate_answer(question: str, sources: List[Dict[str, Any]], chat_history: List[Dict] | None = None) -> str:
    """
    Generate the final answer with the configured free LLM provider.

    Dispatches on LLM_PROVIDER (groq | gemini | huggingface). Raises RuntimeError
    with a clear, actionable message on misconfiguration or API failure so the
    FastAPI layer can surface it cleanly to the frontend.
    """
    prompt = _build_prompt(question, sources, chat_history)

    if LLM_PROVIDER == "groq":
        return _generate_groq(prompt)
    if LLM_PROVIDER == "gemini":
        return _generate_gemini(prompt)
    if LLM_PROVIDER == "huggingface":
        return _generate_huggingface(prompt)

    raise RuntimeError(
        f"Unknown LLM_PROVIDER '{LLM_PROVIDER}'. Use one of: groq, gemini, huggingface."
    )


def _generate_groq(prompt: str) -> str:
    """
    Groq Cloud — recommended free backend (fast, generous limits, no billing).

    Get a free key at https://console.groq.com/keys and set GROQ_API_KEY in .env.
    Uses the OpenAI-style chat API; falls back across models on a 404.
    """
    if not GROQ_API_KEY:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Get a free key at https://console.groq.com/keys "
            "and add it to backend/.env (LLM_PROVIDER=groq)."
        )
    try:
        from groq import Groq
    except ImportError as e:
        raise RuntimeError("groq is not installed. Run: pip install -r requirements.txt") from e

    client = Groq(api_key=GROQ_API_KEY)
    candidates = [GROQ_MODEL] + [m for m in GROQ_FALLBACKS if m != GROQ_MODEL]
    last_error = None

    for model_name in candidates:
        try:
            resp = client.chat.completions.create(
                model=model_name,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,  # low temp -> stays grounded in the context
            )
            return (resp.choices[0].message.content or "").strip()
        except Exception as e:
            msg = str(e).lower()
            last_error = e
            # A decommissioned/unknown model -> try the next; real errors re-raise.
            if "404" in msg or "not found" in msg or "decommission" in msg or "does not exist" in msg:
                continue
            raise RuntimeError(f"Groq API call failed: {e}") from e

    raise RuntimeError(
        f"No available Groq model. Tried {candidates}. Last error: {last_error}. "
        f"See https://console.groq.com/docs/models and set GROQ_MODEL in .env."
    )


def _generate_gemini(prompt: str) -> str:
    """Google Gemini backend (free tier; may be unavailable in some regions)."""
    if not GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Add your free key from "
            "https://aistudio.google.com/ to backend/.env (LLM_PROVIDER=gemini)."
        )
    try:
        import google.generativeai as genai
    except ImportError as e:
        raise RuntimeError("google-generativeai is not installed. Run: pip install -r requirements.txt") from e

    genai.configure(api_key=GEMINI_API_KEY)
    candidates = [GEMINI_MODEL] + [m for m in GEMINI_FALLBACKS if m != GEMINI_MODEL]
    last_error = None

    for model_name in candidates:
        try:
            model = genai.GenerativeModel(model_name)
            response = model.generate_content(prompt)
            return (response.text or "").strip()
        except Exception as e:
            msg = str(e).lower()
            last_error = e
            if "404" in msg or "not found" in msg:
                continue  # model retired -> try next
            # Make the common free-tier-quota error actionable.
            if "429" in msg or "quota" in msg:
                raise RuntimeError(
                    "Gemini free-tier quota exceeded or unavailable in your region. "
                    "Switch to Groq: set LLM_PROVIDER=groq and GROQ_API_KEY in .env."
                ) from e
            raise RuntimeError(f"Gemini API call failed: {e}") from e

    raise RuntimeError(
        f"No available Gemini model. Tried {candidates}. Last error: {last_error}. "
        f"Run `python list_models.py`, or switch to Groq (LLM_PROVIDER=groq)."
    )


def _generate_huggingface(prompt: str) -> str:
    """
    Hugging Face Inference API backend (free, but can be rate-limited / cold).

    Get a free read token at https://huggingface.co/settings/tokens and set
    HF_API_KEY in .env. Uses huggingface_hub (already installed transitively).
    """
    if not HF_API_KEY:
        raise RuntimeError(
            "HF_API_KEY is not set. Get a free token at "
            "https://huggingface.co/settings/tokens and add it to backend/.env "
            "(LLM_PROVIDER=huggingface)."
        )
    try:
        from huggingface_hub import InferenceClient
    except ImportError as e:
        raise RuntimeError("huggingface_hub is not installed. Run: pip install -r requirements.txt") from e

    try:
        client = InferenceClient(model=HF_MODEL, token=HF_API_KEY)
        resp = client.chat_completion(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=512,
            temperature=0.2,
        )
        return (resp.choices[0].message.content or "").strip()
    except Exception as e:
        raise RuntimeError(f"Hugging Face API call failed: {e}") from e


# --------------------------------------------------------------------------- #
# Streaming generation (Feature #5) — token-by-token via a Python generator.
# --------------------------------------------------------------------------- #
def stream_answer(question: str, sources: List[Dict[str, Any]], chat_history: List[Dict] | None = None):
    """
    Yield the answer incrementally (token/chunk at a time) for the active provider.

    The SSE route in main.py wraps each yielded string in an event. On any error
    we yield a sentinel dict {"error": "..."} so the caller can surface it.
    """
    prompt = _build_prompt(question, sources, chat_history)
    try:
        if LLM_PROVIDER == "groq":
            yield from _stream_groq(prompt)
        elif LLM_PROVIDER == "gemini":
            yield from _stream_gemini(prompt)
        elif LLM_PROVIDER == "huggingface":
            yield from _stream_huggingface(prompt)
        else:
            raise RuntimeError(f"Unknown LLM_PROVIDER '{LLM_PROVIDER}'.")
    except Exception as e:
        # Non-streaming fallback message; the route turns this into an error event.
        yield {"error": str(e)}


def _stream_groq(prompt: str):
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is not set. Get a free key at https://console.groq.com/keys.")
    from groq import Groq

    client = Groq(api_key=GROQ_API_KEY)
    candidates = [GROQ_MODEL] + [m for m in GROQ_FALLBACKS if m != GROQ_MODEL]
    last_error = None
    for model_name in candidates:
        try:
            stream = client.chat.completions.create(
                model=model_name,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                stream=True,
            )
            for chunk in stream:
                delta = chunk.choices[0].delta.content
                if delta:
                    yield delta
            return
        except Exception as e:
            msg = str(e).lower()
            last_error = e
            if "404" in msg or "not found" in msg or "decommission" in msg or "does not exist" in msg:
                continue  # retired model -> try next
            raise RuntimeError(f"Groq streaming failed: {e}") from e
    raise RuntimeError(f"No available Groq model. Last error: {last_error}.")


def _stream_gemini(prompt: str):
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set.")
    import google.generativeai as genai

    genai.configure(api_key=GEMINI_API_KEY)
    candidates = [GEMINI_MODEL] + [m for m in GEMINI_FALLBACKS if m != GEMINI_MODEL]
    last_error = None
    for model_name in candidates:
        try:
            model = genai.GenerativeModel(model_name)
            for chunk in model.generate_content(prompt, stream=True):
                if getattr(chunk, "text", None):
                    yield chunk.text
            return
        except Exception as e:
            msg = str(e).lower()
            last_error = e
            if "404" in msg or "not found" in msg:
                continue
            if "429" in msg or "quota" in msg:
                raise RuntimeError(
                    "Gemini free-tier quota exceeded/unavailable. Switch to Groq (LLM_PROVIDER=groq)."
                ) from e
            raise RuntimeError(f"Gemini streaming failed: {e}") from e
    raise RuntimeError(f"No available Gemini model. Last error: {last_error}.")


def _stream_huggingface(prompt: str):
    """HF Inference streaming; falls back to a single yield if streaming is off."""
    if not HF_API_KEY:
        raise RuntimeError("HF_API_KEY is not set.")
    from huggingface_hub import InferenceClient

    client = InferenceClient(model=HF_MODEL, token=HF_API_KEY)
    for chunk in client.chat_completion(
        messages=[{"role": "user", "content": prompt}],
        max_tokens=512,
        temperature=0.2,
        stream=True,
    ):
        delta = chunk.choices[0].delta.content
        if delta:
            yield delta


def _confidence_from_sources(sources: List[Dict[str, Any]]) -> float:
    """
    A simple, honest confidence proxy: the mean similarity of retrieved chunks.

    Higher mean similarity => the question is well-covered by the corpus. This is
    NOT a calibrated probability; it's a useful relative signal for the UI.
    """
    if not sources:
        return 0.0
    return round(sum(s["similarity"] for s in sources) / len(sources), 4)


def prepare_sources(
    question: str,
    mode: str = "hybrid",
    top_k: int = TOP_K_RESULTS,
    use_rerank: bool = True,
) -> Dict[str, Any]:
    """
    Shared retrieval prep used by both /chat and /chat/stream.

    Steps:
      1. Clean the query (typo fix / normalization) — Feature #3.
      2. Retrieve with the chosen mode (semantic | bm25 | hybrid) + optional
         cross-encoder reranking — Features #1 & #2.

    Returns: { sources, corrected_query, query_corrected, mode, search_query }
    """
    from query_cleaner import clean_query
    from retrieval import hybrid_retrieve

    search_query, was_corrected = clean_query(question)
    sources = hybrid_retrieve(search_query, mode=mode, top_k=top_k, use_rerank=use_rerank)
    return {
        "sources": sources,
        "search_query": search_query,
        "corrected_query": search_query if was_corrected else None,
        "query_corrected": was_corrected,
        "mode": mode,
    }


def answer_query(
    question: str,
    chat_history: List[Dict] | None = None,
    top_k: int = TOP_K_RESULTS,
    mode: str = "hybrid",
    use_rerank: bool = True,
) -> Dict[str, Any]:
    """
    Full (non-streaming) RAG round-trip used by POST /chat.

    Returns: { answer, sources, confidence, corrected_query, query_corrected, mode }
    """
    if not question or not question.strip():
        raise ValueError("Question must not be empty.")

    prep = prepare_sources(question, mode=mode, top_k=top_k, use_rerank=use_rerank)
    sources = prep["sources"]

    if not sources:
        return {
            "answer": (
                "I couldn't find anything in the indexed documents. Upload some "
                "files and run ingestion first, then ask again."
            ),
            "sources": [],
            "confidence": 0.0,
            "corrected_query": prep["corrected_query"],
            "query_corrected": prep["query_corrected"],
            "mode": mode,
        }

    # Generate using the cleaned query so the LLM and retrieval stay aligned.
    answer = generate_answer(prep["search_query"], sources, chat_history)

    return {
        "answer": answer,
        "sources": sources,
        "confidence": _confidence_from_sources(sources),
        "corrected_query": prep["corrected_query"],
        "query_corrected": prep["query_corrected"],
        "mode": mode,
    }
