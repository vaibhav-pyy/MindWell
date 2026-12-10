"""The optional risk-triage model: escalate-only, and the chat keeps working when the service fails."""
import requests
from conftest import chat_reply

from app.services import triage_client


class FakeResponse:
    def __init__(self, status, body=None):
        self.status_code = status
        self._body = body or {}

    def json(self):
        return self._body


def _conv(s):
    return s.post("/api/conversations").get_json()["data"]["id"]


def test_disabled_by_default_makes_no_request(app, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no request expected")
    monkeypatch.setattr(requests, "post", boom)
    assert triage_client.check("hello") is None


def test_model_flag_shows_support_and_warns_gemini(app, register_student, fake_ai, monkeypatch):
    app.config["TRIAGE_URL"] = "http://triage:8000"
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse(200, {"model_level": "crisis",
                                                                             "model": {"version": 1}}))
    s = register_student()
    cid = _conv(s)
    fake_ai.queue(chat_reply(reply="Thank you for telling me. How are you doing right now?"))
    r = s.post(f"/api/conversations/{cid}/messages", {"content": "I gave all my books away, I won't need them"})
    data = r.get_json()["data"]
    assert data["safety"]["show_support"] is True
    assert data["assistant_message"]["source"] == "gemini"  # a model flag never replaces the reply
    assert "Safety note" in fake_ai.calls[-1]["system"]


def test_model_cannot_lower_a_rule_crisis(app, register_student, fake_ai, monkeypatch):
    app.config["TRIAGE_URL"] = "http://triage:8000"
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse(200, {"model_level": "none"}))
    s = register_student()
    r = s.post(f"/api/conversations/{_conv(s)}/messages", {"content": "I want to end my life"})
    data = r.get_json()["data"]
    assert data["safety"]["level"] == "crisis"
    assert data["assistant_message"]["source"] == "safety_template"
    assert fake_ai.calls == []


def test_service_down_retries_then_falls_back(app, monkeypatch):
    app.config.update(TRIAGE_URL="http://triage:8000", TRIAGE_MAX_RETRIES=2)
    calls = []

    def down(*a, **k):
        calls.append(1)
        raise requests.ConnectionError("refused")
    monkeypatch.setattr(requests, "post", down)
    monkeypatch.setattr(triage_client.time, "sleep", lambda s: None)
    assert triage_client.check("hello") is None
    assert len(calls) == 3


def test_bad_response_is_ignored(app, monkeypatch):
    app.config["TRIAGE_URL"] = "http://triage:8000"
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse(200, {"model_level": "panic"}))
    assert triage_client.check("hello") is None
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse(422))
    assert triage_client.check("hello") is None
