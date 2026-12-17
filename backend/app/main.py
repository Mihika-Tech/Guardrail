import asyncio

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from app.core.guardrail import Guardrail
from app.core.circuit_breaker import CircuitBreaker, CircuitOpenError
import aiohttp
import time

app = FastAPI(title="Guardrail")

# --- CORS SETTINGS ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

guardrail = Guardrail()
breaker = CircuitBreaker()


# --- OLLAMA GENERATOR (Free, Local, Private) ---
@breaker
async def ollama_generator(prompt: str):
    """
    Connects to Ollama running on your host machine.
    Note: We use 'host.docker.internal' to reach your laptop from inside Docker.
    """
    ollama_url = "http://host.docker.internal:11434/api/generate"

    payload = {
        "model": "llama3.2:3b",          # smaller model: much faster on a laptop
        "prompt": prompt,
        "stream": False,
        "keep_alive": "10m",             # keep the model loaded between requests
        "options": {"num_predict": 200}, # cap the answer length
    }

    timeout = aiohttp.ClientTimeout(total=60)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            async with session.post(ollama_url, json=payload) as response:
                if response.status != 200:
                    error_text = await response.text()
                    raise Exception(f"Ollama Error ({response.status}): {error_text}")

                data = await response.json()
                return data["response"]

        except aiohttp.ClientConnectorError:
            raise Exception("Could not connect to Ollama. Is it running?")
        except asyncio.TimeoutError:
            raise Exception("Ollama took longer than 60 seconds.")


# --- ENDPOINTS ---
@app.post("/analyze")
async def analyze_request(prompt: str, context: str):
    start = time.perf_counter()

    # 1. Retry logic: try the model up to 2 times, but stop at once if the breaker is open
    max_retries = 2
    response = None
    for attempt in range(1, max_retries + 1):
        try:
            response = await ollama_generator(prompt)
            break
        except CircuitOpenError:
            # Retrying can't help: the breaker will block every attempt until it cools down.
            print("Circuit is OPEN. Not retrying.")
            raise HTTPException(status_code=503, detail="Model temporarily unavailable (circuit open). Try again shortly.")
        except Exception as e:
            print(f"Retry {attempt}/{max_retries} due to: {e}")

    if response is None:
        raise HTTPException(status_code=503, detail="Model failed after retries.")

    # 2. Guardrail check
    metrics = guardrail.evaluate(response, context)

    # 3. Return data
    return {
        "metrics": metrics,
        "latency": round((time.perf_counter() - start) * 1000),  # real ms: model call + guardrail check
        "node_health": "OPTIMAL" if metrics["status"] == "HEALTHY" else "DEGRADED",
    }


@app.get("/health")
def health_check():
    return {"status": "Guardrail operational"}