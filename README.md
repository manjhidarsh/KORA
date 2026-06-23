---
sdk: docker
app_port: 7860
---

# KORA — Knowledge-Oriented Retrieval Assistant

> **Ask. Retrieve. Know.** A RAG assistant that answers questions over your own documents with streamed, source-cited answers.

![React](https://img.shields.io/badge/React-18-blue?logo=react)
![Vite](https://img.shields.io/badge/Vite-6-646CFF?logo=vite&logoColor=white)
![TailwindCSS](https://img.shields.io/badge/TailwindCSS-3-blue?logo=tailwindcss)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![ChromaDB](https://img.shields.io/badge/ChromaDB-vector%20store-FF6F61)
![License](https://img.shields.io/badge/License-MIT-green)

<!-- Add your live link once deployed: -->
**Live demo:** [![Hugging Face Space](https://img.shields.io/badge/🤗%20Live%20Demo-Hugging%20Face-yellow)](https://huggingface.co/spaces/darshm/kora)


---

## Features

- **Hybrid retrieval** — semantic (vectors) + BM25 (keywords) fused with Reciprocal Rank Fusion, then **cross-encoder reranking**.
- **Streaming answers** — token-by-token over SSE, with cited sources and relevance scores.
- **Fuzzy query understanding** — local spell-fix/normalization before retrieval.
- **Chat sessions** — auto-titled, persisted, survive refresh.
- **Self-evaluating** — auto-generates test questions from your docs and benchmarks Semantic vs BM25 vs Hybrid.
- **100% free & local** — embeddings + reranker run on-device; only generation uses a free LLM tier (Groq / Gemini / Hugging Face).

## How it works

```
query → spell-fix → [semantic + BM25 → RRF] → cross-encoder rerank → top-k → LLM → streamed answer + sources
```

Semantic search captures meaning; BM25 catches exact terms; RRF fuses them; the cross-encoder reranks the shortlist for precision before the LLM answers — grounded only in the retrieved context.

## Tech stack

**Frontend:** React · Vite · Tailwind CSS
**Backend:** FastAPI · ChromaDB · sentence-transformers (`all-MiniLM-L6-v2`) · cross-encoder (`ms-marco-MiniLM-L-6-v2`) · SQLite
**LLM:** Groq (default) · Gemini · Hugging Face — all free tier

## Run locally

**Backend** (Python 3.11)
```bash
cd backend
python -m venv .venv && .venv\Scripts\activate    # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                               # add GROQ_API_KEY (free: console.groq.com)
python ingest.py                                   # index the sample doc
uvicorn main:app --reload --port 8000
```

**Frontend** (Node 20)
```bash
cd frontend
npm install
npm run dev          # http://localhost:5173
```

## Deploy

One free Hugging Face Space runs the backend and serves the frontend — see **[DEPLOY.md](DEPLOY.md)**.

## License

MIT
