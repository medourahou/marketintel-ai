import asyncio

import psycopg
import redis.asyncio as redis
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.config import DATABASE_URL, REDIS_URL

app = FastAPI(title="MarketIntel API", version="0.1.0")


@app.get("/health")
def health() -> dict:
    """Liveness: the process is running."""
    return {"status": "ok"}


async def check_postgres() -> str:
    async with await psycopg.AsyncConnection.connect(DATABASE_URL, connect_timeout=2) as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT 1")
            await cur.fetchone()
    return "ok"


async def check_redis() -> str:
    client = redis.from_url(REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
    try:
        await client.ping()
    finally:
        await client.aclose()
    return "ok"


@app.get("/health/ready")
async def ready() -> JSONResponse:
    """Readiness: the API can reach its dependencies."""
    checks: dict[str, str] = {}
    for name, check in (("postgres", check_postgres), ("redis", check_redis)):
        try:
            checks[name] = await asyncio.wait_for(check(), timeout=3)
        except Exception as exc:
            # Only the error type: full messages can leak hosts or credentials
            checks[name] = f"error: {type(exc).__name__}"

    all_ok = all(result == "ok" for result in checks.values())
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={"status": "ready" if all_ok else "not_ready", "checks": checks},
    )