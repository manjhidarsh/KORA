"""
retrieval.py
============
Advanced retrieval — Features #1 (Hybrid Search) and #2 (Reranking).

This module upgrades KORA from pure vector search to a modern two-stage
retrieval pipeline:

    user query
       │
       ▼
  ┌─────────────────────────────────────────────┐
  │  STAGE 1 — CANDIDATE GENERATION (top ~20)    │
  │   • Semantic search (ChromaDB embeddings)    │
  │   • BM25 keyword search (term frequency)     │
  │   • Fuse with Reciprocal Rank Fusion (RRF)   │
  └─────────────────────────────────────────────┘
       │
       ▼
  ┌─────────────────────────────────────────────┐
  │  STAGE 2 — RERANK (cross-encoder) -> top 5   │
  │   • cross-encoder/ms-marco-MiniLM-L-6-v2     │
  └─────────────────────────────────────────────┘
       │
       ▼
     LLM

Everything here is free and runs locally (sentence-transformers + rank-bm25).

----------------------------------------------------------------------------
WHY THIS BEATS PURE VECTOR SEARCH (interview notes):

  * Semantic (vector) search is great at *meaning* — it finds "automobile" when
    you search "car". But it can MISS exact matches: rare tokens, error codes,
    product names, acronyms ("CVE-2023-1234") get blurred in embedding space.

  * BM25 (keyword) search is the opposite — it nails exact term matches and rare
    words, but is blind to meaning (no synonyms, no paraphrase).

  * HYBRID gets the best of both. We run both retrievers and FUSE their rankings.
    A chunk that ranks well in EITHER method surfaces; a chunk that ranks well in
    BOTH rises to the top.

  * RERANKING then fixes the biggest weakness of stage 1: bi-encoders (used for
    both embeddings and BM25-scoring) judge query and document *separately*. A
    cross-encoder reads the query and each candidate TOGETHER, so it models their
    interaction directly and produces far more accurate relevance scores — but
    it's expensive, so we only run it on the ~20 candidates, not the whole index.
----------------------------------------------------------------------------
"""

from __future__ import annotations

import functools
from typing import List, Dict, Any

from rag_pipeline import get_collection, embed_texts, TOP_K_RESULTS

# Stage-1 candidate pool size. We over-retrieve (20) then let the reranker pick
# the final TOP_K. Bigger pool = better recall for the reranker to work with.
CANDIDATE_POOL = 20
RERANK_MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"
RRF_K = 60  # RRF damping constant (the standard default from the original paper)


# --------------------------------------------------------------------------- #
# Corpus cache for BM25
# --------------------------------------------------------------------------- #
# BM25 needs the WHOLE tokenized corpus in memory. Rebuilding it on every query
# would be wasteful, so we cache it and only rebuild when the collection size
# changes (i.e. after an upload / delete / re-ingest).
_bm25_cache: Dict[str, Any] = {"count": -1, "bm25": None, "chunks": None}


def _tokenize(text: str) -> List[str]:
    """
    Lowercase word tokenizer for BM25.

    BM25 is a bag-of-words model, so tokenization quality matters: we lowercase
    (case-insensitive matching) and split on non-alphanumerics. Simple and fast;
    good enough for keyword matching without stemming dependencies.
    """
    import re

    return re.findall(r"[a-z0-9]+", text.lower())


def _get_bm25():
    """
    Build (or reuse) the BM25 index over every chunk in the collection.

    Returns (bm25_index, chunks) where `chunks` is a list of chunk dicts aligned
    by position with the BM25 corpus, so a BM25 result index maps back to a chunk.
    """
    from rank_bm25 import BM25Okapi

    collection = get_collection()
    count = collection.count()

    # Cache hit: corpus unchanged since last build.
    if _bm25_cache["count"] == count and _bm25_cache["bm25"] is not None:
        return _bm25_cache["bm25"], _bm25_cache["chunks"]

    if count == 0:
        _bm25_cache.update({"count": 0, "bm25": None, "chunks": []})
        return None, []

    # Pull the entire corpus once. ids come back automatically.
    data = collection.get(include=["documents", "metadatas"])
    ids = data.get("ids", [])
    docs = data.get("documents", [])
    metas = data.get("metadatas", [])

    chunks = [_to_chunk(i, t, m) for i, t, m in zip(ids, docs, metas)]
    tokenized_corpus = [_tokenize(t) for t in docs]
    bm25 = BM25Okapi(tokenized_corpus)

    _bm25_cache.update({"count": count, "bm25": bm25, "chunks": chunks})
    return bm25, chunks


def _to_chunk(cid: str, text: str, meta: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a stored chunk into our standard source dict shape."""
    return {
        "id": cid,
        "text": text,
        "source_file": (meta or {}).get("source_file", "unknown"),
        "page_number": (meta or {}).get("page_number"),
        "chunk_index": (meta or {}).get("chunk_index"),
        "chunk_strategy": (meta or {}).get("chunk_strategy"),
    }


def invalidate_cache() -> None:
    """Call after the corpus changes (upload/delete/reingest) to force a rebuild."""
    _bm25_cache.update({"count": -1, "bm25": None, "chunks": None})


# --------------------------------------------------------------------------- #
# Stage 1a — Semantic search (existing vector retrieval)
# --------------------------------------------------------------------------- #
def semantic_search(query: str, top_n: int = CANDIDATE_POOL) -> List[Dict[str, Any]]:
    """
    Dense vector retrieval via ChromaDB.

    Returns chunks ranked by cosine similarity (1 = identical meaning). This is
    the "understands meaning / synonyms" half of hybrid search.
    """
    collection = get_collection()
    if collection.count() == 0:
        return []

    n = min(top_n, collection.count())
    qvec = embed_texts([query])[0]
    res = collection.query(
        query_embeddings=[qvec],
        n_results=n,
        include=["documents", "metadatas", "distances"],
    )
    ids = res.get("ids", [[]])[0]
    docs = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    dists = res.get("distances", [[]])[0]

    out = []
    for cid, text, meta, dist in zip(ids, docs, metas, dists):
        chunk = _to_chunk(cid, text, meta)
        chunk["semantic_score"] = round(1.0 - float(dist), 4)  # cosine sim
        out.append(chunk)
    return out


# --------------------------------------------------------------------------- #
# Stage 1b — BM25 keyword search
# --------------------------------------------------------------------------- #
def bm25_search(query: str, top_n: int = CANDIDATE_POOL) -> List[Dict[str, Any]]:
    """
    Sparse keyword retrieval via BM25 (Okapi).

    BM25 scores documents by term frequency × inverse document frequency, with
    length normalization. It catches EXACT matches the embedding model glosses
    over — error codes, IDs, rare proper nouns. This is the "exact match" half of
    hybrid search.

    WHEN BM25 WINS OVER SEMANTIC (interview note): queries dominated by a specific
    keyword or identifier — e.g. "CVE-2023-1234", a function name, an SKU, a
    person's surname — where meaning-similarity is useless but the literal token
    is decisive.
    """
    bm25, chunks = _get_bm25()
    if not bm25 or not chunks:
        return []

    scores = bm25.get_scores(_tokenize(query))  # one score per corpus doc

    # Rank document indices by BM25 score, descending, keep the top_n.
    ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_n]

    out = []
    for i in ranked:
        if scores[i] <= 0:
            continue  # zero score = no query term present; not a real match
        chunk = dict(chunks[i])
        chunk["bm25_score"] = round(float(scores[i]), 4)
        out.append(chunk)
    return out


# --------------------------------------------------------------------------- #
# Stage 1c — Reciprocal Rank Fusion
# --------------------------------------------------------------------------- #
def reciprocal_rank_fusion(
    result_lists: List[List[Dict[str, Any]]], k: int = RRF_K
) -> List[Dict[str, Any]]:
    """
    Fuse multiple ranked lists into one, using Reciprocal Rank Fusion.

    HOW RRF WORKS (interview note): for each list, a document at rank r (0-based)
    contributes 1 / (k + r) to its total score. Then we sum a document's
    contributions across all lists and re-sort by that sum.

      score(doc) = Σ_lists  1 / (k + rank_in_that_list)

    Why it's the go-to fusion method:
      * It uses RANK, not raw scores, so it sidesteps the apples-to-oranges
        problem of combining cosine similarities (0–1) with BM25 scores
        (unbounded). No score normalization or tuning needed.
      * The constant k (=60, the paper's default) dampens the influence of very
        top ranks so a single list can't completely dominate the fusion.
      * A document ranked highly by BOTH retrievers accumulates score from both
        and rises to the top — exactly the consensus behavior we want.
    """
    fused: Dict[str, Dict[str, Any]] = {}

    for results in result_lists:
        for rank, chunk in enumerate(results):
            cid = chunk["id"]
            if cid not in fused:
                # Keep the richest copy of the chunk (merge score fields below).
                fused[cid] = dict(chunk)
                fused[cid]["rrf_score"] = 0.0
            else:
                # Carry over any score fields the other list had (semantic/bm25).
                fused[cid].update({k_: v for k_, v in chunk.items() if k_ not in fused[cid]})
            fused[cid]["rrf_score"] += 1.0 / (k + rank)

    merged = sorted(fused.values(), key=lambda c: c["rrf_score"], reverse=True)
    for c in merged:
        c["rrf_score"] = round(c["rrf_score"], 6)
    return merged


# --------------------------------------------------------------------------- #
# Stage 2 — Cross-encoder reranking
# --------------------------------------------------------------------------- #
@functools.lru_cache(maxsize=1)
def _get_reranker():
    """Load the cross-encoder once (~80MB, CPU-friendly)."""
    from sentence_transformers import CrossEncoder

    return CrossEncoder(RERANK_MODEL_NAME)


def _sigmoid(x: float) -> float:
    """Map a raw cross-encoder logit to a friendly 0–1 relevance score."""
    import math

    return 1.0 / (1.0 + math.exp(-x))


def relevance_scores(query: str, texts: List[str]) -> List[float]:
    """
    Cross-encoder relevance of each text to the query, as 0–1 scores.

    Used by the evaluation as a *mode-independent* relevance judge: unlike cosine
    or BM25 scores (which live on different scales per retriever), this scores
    every (query, chunk) pair the same way, so precision is comparable across
    Semantic / BM25 / Hybrid.
    """
    if not texts:
        return []
    reranker = _get_reranker()
    raw = reranker.predict([(query, t) for t in texts])
    return [round(_sigmoid(float(s)), 4) for s in raw]


def rerank(query: str, candidates: List[Dict[str, Any]], top_k: int) -> List[Dict[str, Any]]:
    """
    Re-score candidates with a cross-encoder and return the best `top_k`.

    WHY RERANK (interview note): stage-1 retrievers are bi-encoders — they encode
    the query and each document INDEPENDENTLY into vectors, then compare. That's
    fast (you can pre-index millions of docs) but lossy: the model never sees the
    query and document together, so it can't reason about their precise
    interaction. A cross-encoder feeds (query, document) through the transformer
    JOINTLY, producing a much sharper relevance judgment. The cost is that you
    can't pre-compute it — so the standard recipe is exactly this: cheaply
    retrieve ~20 candidates, then spend the cross-encoder budget reranking just
    those down to the final top-5 the LLM sees.
    """
    if not candidates:
        return []

    reranker = _get_reranker()
    pairs = [(query, c["text"]) for c in candidates]
    scores = reranker.predict(pairs)  # higher = more relevant (raw logits)

    for c, s in zip(candidates, scores):
        c["rerank_score"] = round(_sigmoid(float(s)), 4)

    reranked = sorted(candidates, key=lambda c: c["rerank_score"], reverse=True)
    return reranked[:top_k]


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def hybrid_retrieve(
    query: str,
    mode: str = "hybrid",
    top_k: int = TOP_K_RESULTS,
    use_rerank: bool = True,
) -> List[Dict[str, Any]]:
    """
    Retrieve the final top_k chunks for a query.

    Args:
        mode: "semantic" | "bm25" | "hybrid" (default). Controls stage 1.
        use_rerank: if True, apply the cross-encoder reranker (stage 2).

    Each returned chunk carries:
        retrieval_score : stage-1 score, normalized to 0–1 for display
        rerank_score    : stage-2 cross-encoder score (None if reranking off)
        similarity      : alias of retrieval_score (backwards compatibility)
        + raw semantic_score / bm25_score / rrf_score where applicable
    """
    mode = (mode or "hybrid").lower()

    # ---- Stage 1: candidate generation -----------------------------------
    if mode == "semantic":
        candidates = semantic_search(query, CANDIDATE_POOL)
        _attach_retrieval_score(candidates, "semantic_score")
    elif mode == "bm25":
        candidates = bm25_search(query, CANDIDATE_POOL)
        _attach_retrieval_score(candidates, "bm25_score")
    else:  # hybrid (default)
        sem = semantic_search(query, CANDIDATE_POOL)
        kw = bm25_search(query, CANDIDATE_POOL)
        candidates = reciprocal_rank_fusion([sem, kw], k=RRF_K)
        _attach_retrieval_score(candidates, "rrf_score")

    if not candidates:
        return []

    # ---- Stage 2: rerank (optional) --------------------------------------
    if use_rerank:
        final = rerank(query, candidates, top_k)
    else:
        final = candidates[:top_k]
        for c in final:
            c["rerank_score"] = None

    # Keep `similarity` populated so existing consumers/UI keep working.
    for c in final:
        c["similarity"] = c.get("retrieval_score", 0.0)
    return final


def _attach_retrieval_score(chunks: List[Dict[str, Any]], score_key: str) -> None:
    """
    Normalize whatever stage-1 score we used into a 0–1 `retrieval_score`.

    Semantic scores are already 0–1 (cosine). BM25 and RRF scores are unbounded /
    tiny, so we min-max normalize them WITHIN the candidate set purely so the UI
    progress bars are comparable. (Normalization is for display only — ranking is
    already decided by the raw scores.)
    """
    if not chunks:
        return
    if score_key == "semantic_score":
        for c in chunks:
            c["retrieval_score"] = round(c.get("semantic_score", 0.0), 4)
        return

    vals = [c.get(score_key, 0.0) for c in chunks]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    for c in chunks:
        c["retrieval_score"] = round((c.get(score_key, 0.0) - lo) / span, 4)
