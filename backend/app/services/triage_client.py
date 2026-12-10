"""Client for the risk-triage model service (mlops/). Optional: off unless TRIAGE_URL is set.

The model is a second opinion that can only ADD caution. If the service is slow, down or returns something
unexpected, the chat continues on the rule screen alone. The message text is sent to the service but never logged.
"""
import logging
import time

import requests
from flask import current_app

log = logging.getLogger(__name__)
LEVELS = ("none", "concern", "crisis")


def check(text: str) -> str | None:
    """Return the model's level, or None when the service is disabled or unavailable."""
    url = current_app.config.get("TRIAGE_URL")
    if not url:
        return None
    timeout = current_app.config.get("TRIAGE_TIMEOUT_SECONDS", 1.5)
    retries = current_app.config.get("TRIAGE_MAX_RETRIES", 1)
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        try:
            r = requests.post(url.rstrip("/") + "/v1/triage", json={"text": text}, timeout=timeout)
            ms = (time.perf_counter() - t0) * 1000
            if r.status_code == 200:
                body = r.json()
                level = body.get("model_level")
                if level in LEVELS:
                    log.info("triage ok level=%s model_version=%s latency_ms=%.1f attempt=%d", level,
                             (body.get("model") or {}).get("version"), ms, attempt + 1)
                    return level
                log.warning("triage invalid response latency_ms=%.1f", ms)
                return None
            log.warning("triage http status=%s latency_ms=%.1f attempt=%d", r.status_code, ms, attempt + 1)
            if r.status_code < 500:
                return None
        except requests.RequestException as exc:
            log.warning("triage failed %s attempt=%d", type(exc).__name__, attempt + 1)
        if attempt < retries:
            time.sleep(0.2 * (2 ** attempt))  # exponential backoff
    return None
