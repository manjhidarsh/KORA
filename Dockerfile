# ---------------------------------------------------------------------------
# KORA — single-image build for Hugging Face Spaces (Docker SDK).
# Stage 1 builds the React frontend; stage 2 runs FastAPI and serves that build.
# ---------------------------------------------------------------------------

# ---- Stage 1: build the frontend ----
FROM node:20-slim AS frontend
WORKDIR /fe
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build          # -> /fe/dist

# ---- Stage 2: backend + static frontend ----
FROM python:3.11-slim
WORKDIR /app

# Python deps (CPU-only torch comes in via sentence-transformers).
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Backend source + the built frontend (served at "/").
COPY backend/ ./
COPY --from=frontend /fe/dist ./static

# HF Spaces expects the app on port 7860. Cache models to a writable dir.
ENV CHROMA_PATH=./embeddings \
    DOCS_PATH=./docs \
    HF_HOME=/app/.cache \
    PORT=7860
EXPOSE 7860

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "7860"]
