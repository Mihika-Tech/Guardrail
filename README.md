# Guardrail

Middleware that sits between an app and a language model. It checks whether each answer stays on topic, stops calling the model when it keeps failing, and shows latency and answer quality on a live dashboard.

![Guardrail dashboard](docs/dashboard.png)

## How it works

1. The app sends a **prompt** and a **context**: the facts the answer should stick to.
2. Guardrail sends the prompt to **Llama 3.2 3B**, running locally through Ollama.
3. It embeds the answer and the context with `all-MiniLM-L6-v2` (sentence-transformers) and compares them with cosine similarity. Below **0.3**, the answer is flagged as `HALLUCINATION` (off-topic).
4. It returns the score, the verdict and the measured latency. A React dashboard charts them.

A **circuit breaker** wraps the model call: after 3 failures it opens and blocks calls for 10 seconds, then lets one test call through (half-open). A success closes it again; a failure reopens it. Each request gets two attempts, but retries stop immediately when the breaker is open, and failures return HTTP `503`.

| Part | Tech |
|---|---|
| API | FastAPI, asyncio, aiohttp |
| Check | sentence-transformers, scikit-learn |
| Model | Ollama + Llama 3.2 3B (local) |
| Dashboard | React (Vite), Recharts, Tailwind |
| Runtime | Docker Compose |

## Run it

You need Docker Desktop, Node.js and [Ollama](https://ollama.com).

```bash
# 1. Get the model
ollama pull llama3.2:3b

# 2. Start the API (first build takes a few minutes)
git clone https://github.com/Mihika-Tech/Guardrail.git
cd Guardrail
docker compose up --build

# 3. In a second terminal, start the dashboard
cd frontend
npm install
npm run dev
```

- Dashboard: http://localhost:5173
- API docs (try requests here): http://localhost:8000/docs

Give each prompt a real context. For example, prompt `What is the capital of France?` with context `Paris is the capital of France and its largest city.`

## Results

| Test | Result |
|---|---|
| On-topic answer vs matching context | score 0.81, `HEALTHY` |
| Pasta recipe vs a context about Paris | score 0.03, `HALLUCINATION` |
| Latency with Mistral 7B (CPU) | 52 to 118 s |
| Latency with Llama 3.2 3B, model kept loaded, 200-token cap | 17 to 25 s |

To see the circuit breaker work: quit Ollama, send a few requests, and watch the logs go closed → open → half-open → open. Restart Ollama and the next request after the 10-second cool-down closes it again.

## Limitations

- Similarity measures whether an answer is *on topic*, not whether it is *true*.
- The 0.3 threshold is hand-picked, not tuned on labelled data.
- The breaker's state lives in one process's memory.
- Dashboard data is kept in the browser and resets on refresh.

## Files

- `backend/app/core/guardrail.py`: the similarity check
- `backend/app/core/circuit_breaker.py`: the circuit breaker
- `backend/app/main.py`: the API and retry logic
- `frontend/src/App.jsx`: the dashboard