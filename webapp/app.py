import os
import random
import uuid
from typing import Any, Dict, List, Optional, Tuple

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
import psycopg
from psycopg_pool import ConnectionPool
from psycopg.types.json import Jsonb

DATABASE_URL = os.environ["DATABASE_URL"]

pool = ConnectionPool(conninfo=DATABASE_URL, min_size=1, max_size=10)
app = FastAPI(title="User Event Collector")
templates = Jinja2Templates(directory="templates")

ACTION_POOL = [
    "PAGE_VIEW",
    "CLICK",
    "SEARCH",
    "PURCHASE",
    "SCROLL",
    "LOGIN",
]
PAGE_POOL = ["/", "/home", "/search", "/product", "/checkout", "/profile"]
DEVICE_POOL = ["ios", "android", "web"]


class EventIn(BaseModel):
    user_id: int = Field(..., ge=1)
    action: str
    payload: Optional[Dict[str, Any]] = None


@app.on_event("startup")
def startup() -> None:
    pool.open()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")


@app.on_event("shutdown")
def shutdown() -> None:
    pool.close()


@app.get("/health")
def health() -> Dict[str, str]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
    return {"status": "ok"}


@app.post("/events")
def create_event(event: EventIn) -> Dict[str, Any]:
    payload = event.payload or {}
    event_id = uuid.uuid4()
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO user_events (event_id, user_id, action, payload)
                    VALUES (%s, %s, %s, %s)
                    RETURNING event_ts
                    """,
                    (str(event_id), event.user_id, event.action, Jsonb(payload)),
                )
                (event_ts,) = cur.fetchone()
            conn.commit()
    except psycopg.Error as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {"event_id": str(event_id), "event_ts": event_ts.isoformat()}


def _build_random_event() -> Tuple[str, int, str, Dict[str, Any]]:
    payload = {
        "page": random.choice(PAGE_POOL),
        "duration_ms": random.randint(50, 20_000),
        "device": random.choice(DEVICE_POOL),
        "ab_bucket": random.choice(["control", "variant-a", "variant-b"]),
        "referrer": random.choice(["direct", "ad", "email", "social", "search"]),
    }
    return (
        str(uuid.uuid4()),
        random.randint(1, 10_000),
        random.choice(ACTION_POOL),
        payload,
    )


@app.post("/events/random-bulk")
def create_random_events(count: int = 1000) -> Dict[str, Any]:
    if count < 1 or count > 10_000:
        raise HTTPException(
            status_code=400, detail="count must be between 1 and 10000 inclusive"
        )

    events: List[Tuple[str, int, str, Dict[str, Any]]] = [
        _build_random_event() for _ in range(count)
    ]
    db_params: List[Tuple[str, int, str, Jsonb]] = [
        (event_id, user_id, action, Jsonb(payload))
        for event_id, user_id, action, payload in events
    ]
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO user_events (event_id, user_id, action, payload)
                    VALUES (%s, %s, %s, %s)
                    """,
                    db_params,
                )
            conn.commit()
    except psycopg.Error as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    sample = [
        {"event_id": e[0], "user_id": e[1], "action": e[2], "payload": e[3]}
        for e in events[:3]
    ]
    return {
        "inserted": len(events),
        "sample": sample,
    }


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("index.html", {"request": request})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8080, reload=False)
