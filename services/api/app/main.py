from fastapi import FastAPI

app = FastAPI(title="MarketIntel API", version="0.1.0")


@app.get("/health")
def health() -> dict:
    """Liveness check: the process is running and can answer."""
    return {"status": "ok"}