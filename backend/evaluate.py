"""
evaluate.py
===========
Automated retrieval evaluation for KORA.

Two ideas make this useful (vs. a fixed question list):

  1. AUTO-GENERATED QUESTIONS
     We sample chunks from the indexed corpus and ask the LLM to write a few
     short questions answerable from them. So the eval always reflects YOUR
     documents, not a hardcoded set.

  2. MODE COMPARISON
     We run those questions through all three retrieval modes — Semantic, BM25,
     and Hybrid — and score each, so you can see which retriever wins on your data.

Metrics (both free / local except the answer-generation call):
  * PRECISION    — fraction of retrieved chunks the cross-encoder judges relevant
                   (a mode-independent judge, so scores compare fairly across modes).
  * FAITHFULNESS — similarity between the generated answer and its retrieved
                   context (is the answer grounded, or hallucinated?).

Run:    python evaluate.py
Or hit: POST /evaluate
"""

from __future__ import annotations

import re
from typing import List, Dict, Any

import numpy as np

from rag_pipeline import generate_answer, embed_texts, TOP_K_RESULTS, get_collection
from retrieval import hybrid_retrieve, relevance_scores

MODES = ("semantic", "bm25", "hybrid")
N_QUESTIONS = 3                  # concise on purpose
RELEVANCE_THRESHOLD = 0.5        # cross-encoder sigmoid score for "relevant"


# --------------------------------------------------------------------------- #
# 1. Auto-generate test questions from the corpus
# --------------------------------------------------------------------------- #
def generate_test_questions(n: int = N_QUESTIONS) -> List[str]:
    """
    Ask the LLM to write `n` short questions answerable from a sample of the
    indexed documents. Falls back to nothing if the corpus is empty.
    """
    collection = get_collection()
    if collection.count() == 0:
        return []

    # Sample a handful of chunks spread across the corpus for topic coverage.
    data = collection.get(include=["documents"])
    docs = data.get("documents", [])
    sample = docs[:: max(1, len(docs) // 6)][:6] if docs else []

    # Reuse the grounded generator: pass the sample as "sources" and instruct it
    # to produce questions (the grounding rules suit deriving Qs from the text).
    sources = [{"text": t, "source_file": "corpus", "page_number": None} for t in sample]
    instruction = (
        f"Write exactly {n} short, specific questions that can be answered using "
        f"the context above. Output ONLY the questions, one per line, no numbering."
    )
    raw = generate_answer(instruction, sources)

    # Parse: strip bullets/numbering, keep non-empty lines, cap at n.
    questions = []
    for line in raw.splitlines():
        q = re.sub(r"^\s*[-*\d.)\]]+\s*", "", line).strip()
        if len(q) > 8:
            questions.append(q)
    return questions[:n]


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #
def _cosine(a: List[float], b: List[float]) -> float:
    va, vb = np.array(a), np.array(b)
    denom = (np.linalg.norm(va) * np.linalg.norm(vb)) or 1e-9
    return float(np.dot(va, vb) / denom)


def _precision(question: str, sources: List[Dict[str, Any]]) -> float:
    """Fraction of retrieved chunks the cross-encoder judges relevant."""
    if not sources:
        return 0.0
    scores = relevance_scores(question, [s["text"] for s in sources])
    relevant = sum(1 for s in scores if s >= RELEVANCE_THRESHOLD)
    return round(relevant / len(scores), 3)


def _faithfulness(answer: str, sources: List[Dict[str, Any]]) -> float:
    """Similarity between the answer and its supporting context (groundedness)."""
    if not answer or not sources:
        return 0.0
    context = "\n".join(s["text"] for s in sources)
    ans_vec, ctx_vec = embed_texts([answer, context])
    return round(max(0.0, _cosine(ans_vec, ctx_vec)), 3)


# --------------------------------------------------------------------------- #
# 2. Run the comparison
# --------------------------------------------------------------------------- #
def evaluate(questions: List[str] | None = None) -> Dict[str, Any]:
    """
    Generate questions (if not provided), then score every retrieval mode.

    Returns:
        {
          "questions": [...],
          "modes": [ {mode, avg_precision, avg_faithfulness}, ... ],
          "best_mode": "hybrid"
        }
    """
    questions = questions or generate_test_questions()
    if not questions:
        return {"questions": [], "modes": [], "best_mode": None}

    mode_rows: List[Dict[str, Any]] = []
    for mode in MODES:
        precisions, faiths = [], []
        for q in questions:
            try:
                # Compare raw retrievers (no rerank) to isolate the mode's effect.
                sources = hybrid_retrieve(q, mode=mode, top_k=TOP_K_RESULTS, use_rerank=False)
                answer = generate_answer(q, sources) if sources else ""
                precisions.append(_precision(q, sources))
                faiths.append(_faithfulness(answer, sources))
            except Exception:
                precisions.append(0.0)
                faiths.append(0.0)

        mode_rows.append({
            "mode": mode,
            "avg_precision": round(sum(precisions) / len(precisions), 3),
            "avg_faithfulness": round(sum(faiths) / len(faiths), 3),
        })

    # Best = highest combined precision + faithfulness.
    best = max(mode_rows, key=lambda r: r["avg_precision"] + r["avg_faithfulness"])
    return {"questions": questions, "modes": mode_rows, "best_mode": best["mode"]}


def _print_scorecard(report: Dict[str, Any]) -> None:
    """Render a compact mode-comparison table to the terminal."""
    print("\n" + "=" * 60)
    print("  KORA EVALUATION — retrieval mode comparison")
    print("=" * 60)
    print("  Auto-generated questions:")
    for q in report["questions"]:
        print(f"    • {q}")
    print("-" * 60)
    print(f"  {'Mode':<12}{'Precision':>12}{'Faithfulness':>16}")
    print("-" * 60)
    for r in report["modes"]:
        star = "  ★" if r["mode"] == report["best_mode"] else ""
        print(f"  {r['mode']:<12}{r['avg_precision']:>12}{r['avg_faithfulness']:>16}{star}")
    print("-" * 60)
    print(f"  Best mode: {report['best_mode']}")
    print("=" * 60 + "\n")


def main() -> None:
    _print_scorecard(evaluate())


if __name__ == "__main__":
    main()
