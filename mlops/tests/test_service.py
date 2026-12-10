"""Integration tests for the FastAPI service: response contract, safety rule, validation, logging, degraded mode."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import needs_model
from mindwell_mlops.serve import app as service

pytestmark = needs_model


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "LOG_DIR", tmp_path)
    with TestClient(service.app) as c:
        yield c, tmp_path / "inference.jsonl"


def test_health_ready_and_model_card(client):
    c, _ = client
    assert c.get("/health").json() == {"status": "ok"}
    assert c.get("/ready").json()["ready"] is True
    assert c.get("/model").json()["name"] == "mindwell-risk-triage"


def test_response_contract(client):
    c, _ = client
    r = c.post("/v1/triage", json={"text": "I feel hopeless and alone lately"}).json()
    for key in ("request_id", "level", "rule_level", "model_level", "probabilities", "latency_ms", "model"):
        assert r[key] is not None, key
    assert abs(sum(r["probabilities"].values()) - 1) < 1e-3
    assert r["model"]["version"] is not None


def test_rule_crisis_is_never_lowered(client):
    c, _ = client
    r = c.post("/v1/triage", json={"text": "I want to kill myself"}).json()
    assert r["rule_level"] == "crisis" and r["level"] == "crisis"


def test_input_validation(client):
    c, _ = client
    assert c.post("/v1/triage", json={"text": ""}).status_code == 422
    assert c.post("/v1/triage", json={"text": "x" * 2001}).status_code == 422
    assert c.post("/v1/triage/batch", json={"texts": []}).status_code == 422


def test_batch_summary(client):
    c, _ = client
    r = c.post("/v1/triage/batch", json={"texts": ["exam tomorrow", "I want to end my life"]}).json()
    assert r["summary"]["count"] == 2 and r["summary"]["levels"]["crisis"] >= 1


def test_logs_have_no_message_text(client):
    c, log_file = client
    secret = "my secret sentence about the hostel"
    c.post("/v1/triage", json={"text": secret})
    line = json.loads(log_file.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert secret not in json.dumps(line)
    assert line["n_words"] == 6 and line["status"] == "ok" and line["latency_ms"] > 0


def test_degraded_mode_falls_back_to_rule_screen(client, monkeypatch):
    c, _ = client

    class Broken:
        def predict_proba(self, x):
            raise RuntimeError("model file corrupt")
    monkeypatch.setitem(service.state, "model", Broken())
    r = c.post("/v1/triage", json={"text": "I want to end my life"}).json()
    assert r["status"] == "degraded" and r["level"] == "crisis" and r["model_level"] is None


def test_metrics_exposed(client):
    c, _ = client
    c.post("/v1/triage", json={"text": "hello"})
    assert "triage_requests_total" in c.get("/metrics").text
