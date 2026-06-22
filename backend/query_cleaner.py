"""
query_cleaner.py
================
Fuzzy query understanding — Feature #3.

Cleans noisy user queries BEFORE retrieval so that typos and formatting noise
don't sabotage both BM25 (which needs exact term matches) and the embedding
model (which embeds garbage if you feed it garbage).

What it does:
  * normalize casing + whitespace + stray punctuation
  * fix spelling errors with pyspellchecker (free, local, no API)
  * expand a small, curated set of unambiguous abbreviations

What it deliberately does NOT do:
  * rewrite the user's intent or rephrase the question
  * touch numbers, code-like tokens, ALL-CAPS acronyms, or proper nouns
  * "correct" domain terms it doesn't recognize (those are left untouched)

The guiding principle: only remove noise. A conservative cleaner that
occasionally leaves a typo is far safer than an aggressive one that changes what
the user actually asked.
"""

from __future__ import annotations

import re
import functools
from typing import Tuple

# Curated, unambiguous abbreviation expansions. Kept intentionally tiny — every
# entry here is one we're confident about in this app's domain. Expanding
# aggressively (e.g. "ml" could mean millilitre) would change intent, so we only
# include abbreviations that are clear in a software/ML knowledge-base context.
ABBREVIATIONS = {
    "ml": "machine learning",
    "dl": "deep learning",
    "nlp": "natural language processing",
    "llm": "large language model",
    "rag": "retrieval augmented generation",
    "db": "database",
    "api": "API",  # normalize casing only
    "vapt": "vulnerability assessment and penetration testing",
}


@functools.lru_cache(maxsize=1)
def _get_speller():
    """Load pyspellchecker once (it ships an English frequency dictionary)."""
    from spellchecker import SpellChecker

    return SpellChecker(distance=1)  # edit distance 1 = fast, conservative fixes


def _should_skip_token(token: str) -> bool:
    """
    Decide whether a token is off-limits for spell correction.

    We skip anything that isn't a plain lowercase-ish word, because those are the
    tokens most likely to be proper nouns, acronyms, code, versions, or numbers —
    exactly the things a spellchecker would wrongly "fix".
    """
    if len(token) <= 2:
        return True  # too short to correct reliably (e.g. "ai", "id")
    if any(ch.isdigit() for ch in token):
        return True  # versions / numbers like "gpt4", "v2"
    if token.isupper():
        return True  # acronyms like "PDF", "CORS"
    if not token.isalpha():
        return True  # has punctuation / underscores -> likely code
    return False


def clean_query(query: str) -> Tuple[str, bool]:
    """
    Clean a raw user query.

    Returns:
        (cleaned_query, was_changed)
        - cleaned_query: the noise-reduced query to actually retrieve with
        - was_changed:   True if cleaning altered the text (so the UI can show
                         "Searching for: ...")

    The original is always preserved by the caller; this only affects retrieval.
    """
    if not query or not query.strip():
        return query, False

    original = query

    # 1) Normalize whitespace and collapse repeated punctuation/spaces.
    text = re.sub(r"\s+", " ", query.strip())
    text = re.sub(r"([?!.,]){2,}", r"\1", text)  # "what??" -> "what?"

    # 2) Tokenize on word boundaries while keeping trailing punctuation separate.
    tokens = re.findall(r"\w+|[^\w\s]", text, re.UNICODE)

    speller = _get_speller()
    rebuilt: list[str] = []

    for tok in tokens:
        low = tok.lower()

        # 2a) Expand a known, unambiguous abbreviation.
        if low in ABBREVIATIONS:
            rebuilt.append(ABBREVIATIONS[low])
            continue

        # 2b) Leave punctuation and skip-listed tokens exactly as-is.
        if not tok.isalnum() or _should_skip_token(tok):
            rebuilt.append(tok)
            continue

        # 2c) Only correct words the speller flags as unknown — this avoids
        #     "fixing" correctly-spelled words into something else.
        if tok.lower() in speller:
            rebuilt.append(tok)
            continue

        suggestion = speller.correction(tok.lower())
        if suggestion and suggestion != tok.lower():
            # Preserve original capitalization style (Title-case / lower).
            rebuilt.append(suggestion.capitalize() if tok[0].isupper() else suggestion)
        else:
            rebuilt.append(tok)  # no confident suggestion -> keep original

    # 3) Re-join: glue punctuation back to the preceding word, words with spaces.
    cleaned = ""
    for i, tok in enumerate(rebuilt):
        if i > 0 and re.match(r"^[^\w\s]$", tok):
            cleaned += tok  # punctuation attaches to previous token
        elif i > 0:
            cleaned += " " + tok
        else:
            cleaned += tok

    cleaned = cleaned.strip()
    return cleaned, (cleaned.lower() != original.strip().lower())
