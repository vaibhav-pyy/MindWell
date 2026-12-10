"""FastAPI inference service for the risk-triage model.

Endpoints: POST /v1/triage, POST /v1/triage/batch, GET /health, GET /ready, GET /model, GET /metrics

Every request is logged as one JSON line (LOG_DIR/inference.jsonl) with latency, levels and model version.
The message text itself is never logged or stored: only its length and a short hash, so the logs hold no
student data. If the model fails, the service still answers from the rule screen and marks the reply degraded.
"""
import hashlib
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import joblib
import numpy as np
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, Field

from .. import LABELS, ROOT
from ..preprocess import normalize
from ..triage import combine, decide, safety

MODEL_DIR = Path(os.environ.get("MODEL_DIR", ROOT / "models" / "champion"))
LOG_DIR = Path(os.environ.get("LOG_DIR", ROOT / "logs"))

REQUESTS = Counter("triage_requests_total", "Triage requests", ["level", "status"])
LATENCY = Histogram("triage_latency_seconds", "Model + rule latency per message",
                    buckets=(0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25))
MODEL_INFO = Gauge("triage_model_info", "Loaded model version", ["name", "version", "git_commit"])

log = logging.getLogger("triage")
state = {}


class TriageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000, examples=["I feel hopeless about my exams"])


class BatchIn(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=100)


def load_model():
    card = json.loads((MODEL_DIR / "model_card.json").read_text(encoding="utf-8"))
    model = joblib.load(MODEL_DIR / "model.joblib")
    order = [list(model.classes_).index(c) for c in LABELS]
    return model, card, order


def _logger():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(LOG_DIR / "inference.jsonl", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    log.handlers[:] = [handler, logging.StreamHandler()]
    log.setLevel(logging.INFO)
    log.propagate = False


@asynccontextmanager
async def lifespan(app):
    _logger()
    try:
        state["model"], state["card"], state["order"] = load_model()
        MODEL_INFO.labels(state["card"]["name"], str(state["card"]["registry_version"]),
                          state["card"]["git_commit"]).set(1)
    except Exception as exc:  # the service still runs on the rule screen alone
        state["load_error"] = f"{type(exc).__name__}: {exc}"
        log.error(json.dumps({"event": "model_load_failed", "error": state["load_error"]}))
    yield


app = FastAPI(title="MindWell risk-triage service", version="1.0.0", lifespan=lifespan)


def triage_one(text):
    t0 = time.perf_counter()
    rule = safety.screen(text)
    out = {"request_id": uuid.uuid4().hex[:12], "rule_level": rule, "status": "ok"}
    try:
        p = state["model"].predict_proba([normalize(text)])[0][state["order"]]
        model_level = str(decide(p, state["card"]["crisis_threshold"])[0])
        out["probabilities"] = {c: round(float(x), 4) for c, x in zip(LABELS, p, strict=False)}
    except Exception as exc:
        model_level, out["status"] = None, "degraded"
        out["error"] = type(exc).__name__
    out["model_level"] = model_level
    out["level"] = combine(rule, model_level or "none")
    seconds = time.perf_counter() - t0
    out["latency_ms"] = round(seconds * 1000, 3)
    card = state.get("card") or {}
    out["model"] = {"name": card.get("name"), "version": card.get("registry_version"),
                    "run_id": card.get("mlflow_run_id"), "git_commit": card.get("git_commit")}
    LATENCY.observe(seconds)
    REQUESTS.labels(out["level"], out["status"]).inc()
    log.info(json.dumps({
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()), "request_id": out["request_id"],
        "status": out["status"], "model_version": card.get("registry_version"),
        "text_sha256": hashlib.sha256(text.encode()).hexdigest()[:16], "n_chars": len(text),
        "n_words": len(text.split()), "rule_level": rule, "model_level": model_level, "level": out["level"],
        "p_crisis": out.get("probabilities", {}).get("crisis"), "latency_ms": out["latency_ms"]}))
    return out


@app.post("/v1/triage")
def triage(body: TriageIn):
    return triage_one(body.text)


@app.post("/v1/triage/batch")
def triage_batch(body: BatchIn):
    t0 = time.perf_counter()
    results = [triage_one(t[:2000]) for t in body.texts]
    levels = [r["level"] for r in results]
    return {"results": results, "summary": {
        "count": len(results), "levels": {c: levels.count(c) for c in LABELS},
        "degraded": sum(r["status"] != "ok" for r in results),
        "total_ms": round((time.perf_counter() - t0) * 1000, 2),
        "p95_ms": round(float(np.percentile([r["latency_ms"] for r in results], 95)), 3)}}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready(request: Request):
    if "model" not in state:
        return PlainTextResponse(json.dumps({"ready": False, "error": state.get("load_error")}), status_code=503,
                                 media_type="application/json")
    return {"ready": True, "model_version": state["card"]["registry_version"]}


@app.get("/model")
def model_card():
    return state.get("card") or {"error": state.get("load_error")}


@app.get("/metrics")
def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)
