"""Factory Investigator Agent: the Hugging Face Space backend.

  browser on nitishsingh.com --POST /investigate--> this FastAPI app
  this app runs the agent loop (agent.py), which calls tools (tools.py)
  every step streams back to the browser as a Server-Sent Event
"""

import json
import os
import time
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import agent
import factory_data
from tools import get_dataset_overview

# Only these websites may call the API from a browser (CORS).
# CORS protects browsers, not the server: curl can still call it, hence the limits below.
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "ALLOWED_ORIGINS",
        "https://nitishsingh.com,https://www.nitishsingh.com,https://nitman118.github.io,http://localhost:4321",
    ).split(",")
    if o.strip()
]

# Cost guardrails for the paid language model. Replay mode is free and unlimited.
PER_VISITOR_LIMIT = int(os.getenv("PER_VISITOR_LIMIT", "5"))  # LLM runs per visitor per hour
DAILY_LLM_LIMIT = int(os.getenv("DAILY_LLM_LIMIT", "100"))  # LLM runs per day for everyone

app = FastAPI(title="Factory Investigator Agent")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

_visitor_runs: dict[str, deque] = defaultdict(deque)
_daily = {"day": time.strftime("%Y-%m-%d"), "runs": 0}


def _llm_allowed(visitor: str) -> tuple[bool, str]:
    if not agent.llm_configured():
        return False, "No language model is configured on the server, so this is the scripted replay."
    today = time.strftime("%Y-%m-%d")
    if _daily["day"] != today:
        _daily.update(day=today, runs=0)
    runs = _visitor_runs[visitor]
    while runs and runs[0] < time.time() - 3600:
        runs.popleft()
    if len(runs) >= PER_VISITOR_LIMIT:
        return False, f"You've used the live model {PER_VISITOR_LIMIT} times this hour, so this is the scripted replay."
    if _daily["runs"] >= DAILY_LLM_LIMIT:
        return False, "Today's budget for the live model is used up, so this is the scripted replay."
    runs.append(time.time())
    _daily["runs"] += 1
    return True, ""


class Question(BaseModel):
    question: str = Field(..., min_length=5, max_length=500)
    mode: str = Field("auto", pattern="^(auto|replay)$")


@app.get("/")
def health():
    return {
        "status": "ok",
        "llm_configured": agent.llm_configured(),
        "model": agent.llm_model() if agent.llm_configured() else None,
        "data_range": [str(factory_data.START.date()), str(factory_data.TODAY.date())],
    }


@app.get("/dataset")
def dataset():
    return get_dataset_overview()["result"]


@app.post("/investigate")
def investigate(q: Question, request: Request):
    visitor = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    use_llm, notice = (False, "") if q.mode == "replay" else _llm_allowed(visitor)

    def stream():
        if notice:
            yield f"data: {json.dumps({'type': 'notice', 'text': notice})}\n\n"
        for event in agent.run_agent(q.question.strip(), use_llm=use_llm):
            yield f"data: {json.dumps(event, default=str)}\n\n"
        yield "data: {\"type\": \"done\"}\n\n"

    # Server-Sent Events: one "data: {...}" line per step, sent as soon as it happens.
    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
