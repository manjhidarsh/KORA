"""
ingest.py
=========
Document ingestion pipeline for the RAG chatbot.

Pipeline:
  1. Load every PDF / Markdown / TXT file from the docs folder.
  2. Split each document into chunks using ONE of three strategies (selectable).
  3. Embed each chunk locally with sentence-transformers.
  4. Store chunks + embeddings + rich metadata in ChromaDB.
  5. Print an ingestion summary (docs loaded, chunks created, time taken).

Run from the backend/ directory:
    python ingest.py                      # uses CHUNK_STRATEGY from .env
    python ingest.py --strategy fixed     # 512-token windows, 50 overlap
    python ingest.py --strategy sentence  # sentence-boundary chunks
    python ingest.py --strategy paragraph # paragraph-boundary chunks
    python ingest.py --reset              # wipe collection before ingesting

The three chunking functions are heavily commented because the tradeoffs between
them are a core talking point: chunking is the single biggest lever on retrieval
quality in a RAG system.
"""

from __future__ import annotations

import os
import re
import time
import glob
import argparse
import datetime
from typing import List, Dict, Any

from rag_pipeline import (
    DOCS_PATH,
    DEFAULT_CHUNK_STRATEGY,
    EMBED_MODEL_NAME,
    embed_texts,
    get_collection,
    get_chroma_client,
    COLLECTION_NAME,
)

# Accepted file extensions.
SUPPORTED_EXTS = (".pdf", ".md", ".markdown", ".txt")


# --------------------------------------------------------------------------- #
# Document loading
# --------------------------------------------------------------------------- #
def load_documents(docs_path: str) -> List[Dict[str, Any]]:
    """
    Load all supported files from `docs_path`.

    Returns a flat list of "pages", one dict per page (PDF) or per file
    (markdown/txt):  { "text", "source_file", "page_number" }

    PDFs are split per page so we can attach real page numbers to chunks — this
    is what lets the UI show "report.pdf (page 4)" next to each source.
    """
    if not os.path.isdir(docs_path):
        raise FileNotFoundError(
            f"Docs folder not found: {docs_path}. Create it and drop in some "
            f"PDF / MD / TXT files."
        )

    paths = [
        p
        for p in glob.glob(os.path.join(docs_path, "**", "*"), recursive=True)
        if os.path.isfile(p) and p.lower().endswith(SUPPORTED_EXTS)
    ]

    if not paths:
        # Empty /docs is a common first-run mistake — fail loudly and helpfully.
        raise ValueError(
            f"No supported documents found in {docs_path}. "
            f"Add files with extensions: {', '.join(SUPPORTED_EXTS)}"
        )

    pages: List[Dict[str, Any]] = []
    for path in sorted(paths):
        fname = os.path.basename(path)
        ext = os.path.splitext(path)[1].lower()
        try:
            if ext == ".pdf":
                pages.extend(_load_pdf(path, fname))
            else:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read()
                if text.strip():
                    pages.append({"text": text, "source_file": fname, "page_number": None})
        except Exception as e:
            # Skip a single bad file rather than aborting the whole ingest.
            print(f"  ! Skipping {fname}: {e}")

    return pages


def _load_pdf(path: str, fname: str) -> List[Dict[str, Any]]:
    """Extract text per page from a PDF using pypdf."""
    from pypdf import PdfReader

    reader = PdfReader(path)
    out = []
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if text.strip():
            out.append({"text": text, "source_file": fname, "page_number": i})
    return out


# --------------------------------------------------------------------------- #
# Chunking strategies
# --------------------------------------------------------------------------- #
# Each function takes raw text and returns a list of chunk strings.
# The tradeoffs are documented inline — this is the interview-critical part.


def chunk_fixed(text: str, chunk_tokens: int = 512, overlap_tokens: int = 50) -> List[str]:
    """
    FIXED-SIZE (TOKEN) CHUNKING — 512 tokens, 50-token overlap.

    How: tokenize with the embedding model's own tokenizer, then slide a fixed
    window across the token stream, decoding each window back to text. The
    overlap carries context across boundaries so a sentence split mid-window is
    still recoverable in the neighboring chunk.

    Tradeoff:
      + Predictable, uniform chunk sizes — plays nicely with model context
        limits and keeps embedding quality consistent.
      + Overlap reduces the "lost at the boundary" failure mode.
      - Blind to semantics: it will happily cut through the middle of a sentence
        or idea, which can dilute an embedding's meaning.
      Use when: documents are long and unstructured (e.g. scraped text) and you
      want guaranteed, even coverage.
    """
    from transformers import AutoTokenizer

    # Cache the tokenizer on the function object so we load it only once.
    if not hasattr(chunk_fixed, "_tok"):
        chunk_fixed._tok = AutoTokenizer.from_pretrained(f"sentence-transformers/{EMBED_MODEL_NAME}")
    tok = chunk_fixed._tok

    token_ids = tok.encode(text, add_special_tokens=False)
    if not token_ids:
        return []

    step = max(1, chunk_tokens - overlap_tokens)  # how far the window advances
    chunks = []
    for start in range(0, len(token_ids), step):
        window = token_ids[start : start + chunk_tokens]
        chunk_text = tok.decode(window, skip_special_tokens=True).strip()
        if chunk_text:
            chunks.append(chunk_text)
        if start + chunk_tokens >= len(token_ids):
            break  # last window already covered the tail
    return chunks


def chunk_sentence(text: str, max_sentences: int = 5, overlap_sentences: int = 1) -> List[str]:
    """
    SENTENCE-BOUNDARY CHUNKING — group N sentences per chunk, 1-sentence overlap.

    How: split text into sentences with a lightweight regex, then group a small
    number of sentences together. One sentence of overlap preserves the thread
    of an argument across chunk boundaries.

    Tradeoff:
      + Respects natural language units, so embeddings capture coherent ideas —
        usually the best default for prose, articles, and documentation.
      + Chunks stay semantically clean (no mid-sentence cuts).
      - Sentence length varies, so chunk sizes are uneven; very long sentences
        can still produce large chunks.
      - Regex sentence splitting is imperfect on abbreviations / decimals.
      Use when: content is well-written prose (default choice for most docs).
    """
    # Split on sentence-ending punctuation followed by whitespace.
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    sentences = [s.strip() for s in sentences if s.strip()]
    if not sentences:
        return []

    step = max(1, max_sentences - overlap_sentences)
    chunks = []
    for start in range(0, len(sentences), step):
        group = sentences[start : start + max_sentences]
        if group:
            chunks.append(" ".join(group))
        if start + max_sentences >= len(sentences):
            break
    return chunks


def chunk_paragraph(text: str) -> List[str]:
    """
    PARAGRAPH-BOUNDARY CHUNKING — split on blank lines.

    How: split on one-or-more blank lines (the natural paragraph delimiter in
    markdown / plain text). Each paragraph becomes a chunk.

    Tradeoff:
      + Maximum semantic coherence: a paragraph is usually one complete thought,
        so retrieval returns self-contained, highly readable context.
      + Great for structured docs (markdown, reports) where authors already
        organized meaning into paragraphs.
      - Highly variable chunk sizes: a one-line paragraph and a page-long one are
        treated the same, which can hurt retrieval granularity.
      - Poor fit for documents without clear paragraph breaks (e.g. PDF dumps).
      Use when: source is clean, well-structured markdown or formatted text.
    """
    # Split on 2+ newlines (allowing surrounding spaces/tabs).
    paragraphs = re.split(r"\n\s*\n", text.strip())
    return [p.strip() for p in paragraphs if p.strip()]


# Strategy registry — keeps the dispatch logic clean and the CLI honest.
CHUNKERS = {
    "fixed": chunk_fixed,
    "sentence": chunk_sentence,
    "paragraph": chunk_paragraph,
}


def chunk_text(text: str, strategy: str) -> List[str]:
    """Dispatch to the requested chunking strategy."""
    if strategy not in CHUNKERS:
        raise ValueError(f"Unknown chunk strategy '{strategy}'. Choose from {list(CHUNKERS)}.")
    return CHUNKERS[strategy](text)


# --------------------------------------------------------------------------- #
# Ingestion driver
# --------------------------------------------------------------------------- #
def reset_collection() -> None:
    """Delete and recreate the collection — used by --reset and re-ingest."""
    client = get_chroma_client()
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass  # collection may not exist yet; that's fine


def ingest(strategy: str = DEFAULT_CHUNK_STRATEGY, docs_path: str = DOCS_PATH, reset: bool = True) -> Dict[str, Any]:
    """
    Run the full ingestion pipeline and return a summary dict.

    By default we reset the collection so re-ingesting with a new strategy gives
    a clean, single-strategy index (mixing strategies muddies evaluation).
    """
    start = time.time()

    if reset:
        reset_collection()

    pages = load_documents(docs_path)

    collection = get_collection()
    timestamp = datetime.datetime.utcnow().isoformat()

    all_ids: List[str] = []
    all_texts: List[str] = []
    all_metas: List[Dict[str, Any]] = []

    per_file_counts: Dict[str, int] = {}

    for page in pages:
        chunks = chunk_text(page["text"], strategy)
        for idx, chunk in enumerate(chunks):
            uid = f"{page['source_file']}::p{page['page_number']}::c{idx}::{strategy}"
            all_ids.append(uid)
            all_texts.append(chunk)
            all_metas.append(
                {
                    "source_file": page["source_file"],
                    # Chroma metadata can't store None — use -1 sentinel for "no page".
                    "page_number": page["page_number"] if page["page_number"] is not None else -1,
                    "chunk_index": idx,
                    "chunk_strategy": strategy,
                    "timestamp": timestamp,
                }
            )
            per_file_counts[page["source_file"]] = per_file_counts.get(page["source_file"], 0) + 1

    if not all_texts:
        raise ValueError("Documents loaded but produced zero chunks. Check file contents.")

    # Embed + store in batches to keep memory bounded on large corpora.
    BATCH = 128
    for i in range(0, len(all_texts), BATCH):
        batch_texts = all_texts[i : i + BATCH]
        embeddings = embed_texts(batch_texts)
        collection.add(
            ids=all_ids[i : i + BATCH],
            documents=batch_texts,
            embeddings=embeddings,
            metadatas=all_metas[i : i + BATCH],
        )

    elapsed = time.time() - start

    summary = {
        "docs_loaded": len(set(p["source_file"] for p in pages)),
        "pages_loaded": len(pages),
        "chunks_created": len(all_texts),
        "strategy": strategy,
        "per_file_counts": per_file_counts,
        "time_taken_sec": round(elapsed, 2),
    }
    _print_summary(summary)
    return summary


def _print_summary(s: Dict[str, Any]) -> None:
    """Pretty ingestion scorecard for the terminal."""
    print("\n" + "=" * 52)
    print("  INGESTION COMPLETE")
    print("=" * 52)
    print(f"  Strategy          : {s['strategy']}")
    print(f"  Documents loaded  : {s['docs_loaded']}")
    print(f"  Pages loaded      : {s['pages_loaded']}")
    print(f"  Chunks created    : {s['chunks_created']}")
    print(f"  Time taken        : {s['time_taken_sec']}s")
    print("-" * 52)
    print("  Chunks per file:")
    for fname, count in s["per_file_counts"].items():
        print(f"    - {fname}: {count}")
    print("=" * 52 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest documents into ChromaDB for RAG.")
    parser.add_argument(
        "--strategy",
        choices=list(CHUNKERS),
        default=DEFAULT_CHUNK_STRATEGY,
        help="Chunking strategy (default from CHUNK_STRATEGY env var).",
    )
    parser.add_argument("--docs", default=DOCS_PATH, help="Path to docs folder.")
    parser.add_argument(
        "--reset",
        action="store_true",
        default=True,
        help="Wipe the collection before ingesting (default: True).",
    )
    parser.add_argument(
        "--no-reset",
        dest="reset",
        action="store_false",
        help="Append to the existing collection instead of resetting.",
    )
    args = parser.parse_args()

    try:
        ingest(strategy=args.strategy, docs_path=args.docs, reset=args.reset)
    except (FileNotFoundError, ValueError) as e:
        print(f"\n[ingest] ERROR: {e}\n")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
