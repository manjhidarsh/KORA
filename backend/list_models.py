"""
list_models.py
==============
Utility: print every Gemini model your API key can use with generateContent.

Run:  python list_models.py

Use this if you hit a 404 "model not found" — pick a listed model and set it in
.env as GEMINI_MODEL=<name>.
"""

from __future__ import annotations

from rag_pipeline import GEMINI_API_KEY


def main() -> None:
    if not GEMINI_API_KEY:
        print("GEMINI_API_KEY is not set. Add it to backend/.env first.")
        raise SystemExit(1)

    import google.generativeai as genai

    genai.configure(api_key=GEMINI_API_KEY)

    print("\nModels supporting generateContent for your key:\n")
    found = False
    for m in genai.list_models():
        if "generateContent" in getattr(m, "supported_generation_methods", []):
            found = True
            # Strip the "models/" prefix for use in GEMINI_MODEL.
            print(f"  - {m.name.replace('models/', '')}")
    if not found:
        print("  (none found — check that your key is valid)")
    print()


if __name__ == "__main__":
    main()
