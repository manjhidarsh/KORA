# Deploying KORA (free)

One **Hugging Face Space** (Docker) runs the FastAPI backend *and* serves the
React frontend — a single free URL, no CORS. The Space never expires; it only
sleeps after ~48h of no traffic and auto-wakes on the next visit.

> Note: free Spaces have **no persistent disk** — uploaded files and chat history
> reset on rebuild. The bundled `backend/docs/sample.md` is auto-ingested on
> startup, so the demo always works on first open.

---

## Step 1 — Push to GitHub

From the project root:

```bash
git init
git add .
git commit -m "KORA: RAG assistant"
git branch -M main
git remote add origin https://github.com/<you>/kora.git   # create this empty repo on github.com first
git push -u origin main
```

`.gitignore` already excludes `.env`, `node_modules`, the vector store, and the
SQLite DB — secrets and build junk won't be pushed.

---

## Step 2 — Create the Hugging Face Space

1. Sign up at **https://huggingface.co**.
2. **New → Space** → name it `kora` → **SDK: Docker** (blank template) → Create.
3. The Space gives you a git URL like `https://huggingface.co/spaces/<you>/kora`.

## Step 3 — Push the code to the Space

Easiest is to push this same repo to the Space's git remote:

```bash
git remote add space https://huggingface.co/spaces/<you>/kora
git push space main
```

When prompted for a password, use a **Hugging Face access token**
(Settings → Access Tokens → New token, role *write*).

> The Space's `README.md` needs Docker metadata at the very top. Hugging Face
> adds it automatically when you create the Space via the UI; if it complains,
> prepend this block to `README.md` **on the Space** (not needed on GitHub):
>
> ```
> ---
> title: KORA
> emoji: 🛰️
> colorFrom: orange
> colorTo: indigo
> sdk: docker
> app_port: 7860
> ---
> ```

## Step 4 — Add your API key

In the Space: **Settings → Variables and secrets → New secret**

| Name           | Value                    |
| -------------- | ------------------------ |
| `GROQ_API_KEY` | your free Groq key       |
| `LLM_PROVIDER` | `groq`                   |

Get a free key at **https://console.groq.com/keys**.

## Step 5 — Build & open

The Space builds the Dockerfile (first build is slow — it downloads the models).
When it finishes, open the Space URL. Done. 🎉

---

## Updating

Push changes and both remotes rebuild:

```bash
git add . && git commit -m "update"
git push origin main      # GitHub
git push space  main      # redeploys the Space
```

## Troubleshooting

- **Build fails on a Python package** — switch the Dockerfile base from
  `python:3.11-slim` to `python:3.11` (includes build tools).
- **"GROQ_API_KEY not set"** — add it as a Space secret (Step 4) and restart.
- **First answer is slow** — the embedding + reranker models load on first use;
  subsequent calls are fast.
