"""Maintenance Note Classifier: the Hugging Face Space backend.

Flow of one request:
  browser on nitishsingh.com  --POST /classify-->  this FastAPI app
  this app  --runs-->  zero-shot model (loaded once, kept in memory)
  this app  --JSON scores-->  browser, which draws the bars
"""

import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

MODEL_ID = os.getenv("MODEL_ID", "facebook/bart-large-mnli")
MAX_NOTE_CHARS = 1000
MAX_LABELS = 10

DEFAULT_LABELS = [
    "mechanical wear",
    "electrical fault",
    "hydraulic or pneumatic leak",
    "lubrication problem",
    "sensor fault",
    "software or control error",
    "operator or setup error",
]

# The sentence the model checks for every label. Wording matters: it frames
# the task for a model that was trained on general "does A imply B" pairs.
HYPOTHESIS_TEMPLATE = "This maintenance note describes a {}."

# Only these websites may call the API from a browser (CORS).
# Anyone can still call it with curl: CORS protects browsers, not servers.
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "ALLOWED_ORIGINS",
        "https://nitishsingh.com,https://www.nitishsingh.com,"
        "https://nitman118.github.io,http://localhost:4321",
    ).split(",")
    if o.strip()
]

classifier = None  # filled in at startup


def load_classifier():
    from transformers import pipeline

    return pipeline("zero-shot-classification", model=MODEL_ID, device=-1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load the model once when the server starts, not on every request.
    global classifier
    if classifier is None:
        classifier = load_classifier()
    yield


app = FastAPI(title="Maintenance Note Classifier", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class ClassifyRequest(BaseModel):
    note: str = Field(..., min_length=3, max_length=MAX_NOTE_CHARS)
    labels: list[str] | None = None
    multi_label: bool = True


class LabelScore(BaseModel):
    label: str
    score: float


class ClassifyResponse(BaseModel):
    note: str
    top: str
    scores: list[LabelScore]
    model: str
    elapsed_ms: int


@app.get("/")
def health():
    return {
        "status": "ok",
        "model": MODEL_ID,
        "default_labels": DEFAULT_LABELS,
        "allowed_origins": ALLOWED_ORIGINS,
    }


@app.post("/classify", response_model=ClassifyResponse)
def classify(req: ClassifyRequest):
    labels = [l.strip() for l in (req.labels or DEFAULT_LABELS) if l.strip()]
    labels = list(dict.fromkeys(labels))  # drop duplicates, keep order
    if not 2 <= len(labels) <= MAX_LABELS:
        raise HTTPException(422, f"Give between 2 and {MAX_LABELS} labels.")

    started = time.perf_counter()
    out = classifier(
        req.note.strip(),
        candidate_labels=labels,
        hypothesis_template=HYPOTHESIS_TEMPLATE,
        # multi_label=True scores each label on its own (a note can be both
        # "lubrication problem" and "mechanical wear"); False makes them sum to 1.
        multi_label=req.multi_label,
    )
    elapsed_ms = int((time.perf_counter() - started) * 1000)

    scores = [
        LabelScore(label=l, score=round(float(s), 4))
        for l, s in zip(out["labels"], out["scores"])
    ]
    return ClassifyResponse(
        note=req.note.strip(),
        top=scores[0].label,
        scores=scores,
        model=MODEL_ID,
        elapsed_ms=elapsed_ms,
    )
