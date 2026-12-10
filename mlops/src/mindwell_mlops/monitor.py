"""Monitoring report from the inference log: health, latency, and drift against the training data.

Reads logs/inference.jsonl (no message text in it) and writes reports/monitoring.json. Checks:
  * error / degraded rate and p50 / p95 / p99 latency
  * share of each level vs the training class mix (a jump in "crisis" may mean drift or a real event)
  * population stability index (PSI) of message length vs training: > 0.2 is a common "investigate" threshold
Exit code 1 if any alert fires, so it can run as a scheduled job or CI step.
"""
import json
import sys

import numpy as np
import pandas as pd

from . import LABELS, ROOT

PSI_ALERT, DEGRADED_ALERT, P95_ALERT_MS = 0.2, 0.01, 50.0


def psi(expected, actual, bins):
    e = np.histogram(expected, bins)[0] / max(len(expected), 1) + 1e-4
    a = np.histogram(actual, bins)[0] / max(len(actual), 1) + 1e-4
    return float(np.sum((a - e) * np.log(a / e)))


def report(log_path=None):
    log_path = log_path or ROOT / "logs" / "inference.jsonl"
    rows = [json.loads(line) for line in open(log_path, encoding="utf-8") if line.startswith("{\"ts\"")]
    df = pd.DataFrame(rows)
    train = pd.read_csv(ROOT / "data" / "train.csv")
    train_words = train.text.str.split().str.len()
    bins = [0, 4, 6, 8, 10, 12, 15, 20, 30, 1000]
    lat = df.latency_ms
    out = {
        "requests": int(len(df)),
        "degraded_rate": round(float((df.status != "ok").mean()), 4),
        "latency_ms": {"p50": round(float(lat.quantile(.5)), 3), "p95": round(float(lat.quantile(.95)), 3),
                       "p99": round(float(lat.quantile(.99)), 3)},
        "level_share": {c: round(float((df.level == c).mean()), 4) for c in LABELS},
        "training_share": {c: round(float((train.label == c).mean()), 4) for c in LABELS},
        "rule_vs_model_disagreement": round(float((df.rule_level != df.model_level).mean()), 4),
        "length_psi": round(psi(train_words, df.n_words, bins), 4),
        "model_versions": df.model_version.astype(str).value_counts().to_dict(),
    }
    alerts = []
    if out["length_psi"] > PSI_ALERT:
        alerts.append(f"input drift: message-length PSI {out['length_psi']} > {PSI_ALERT}")
    if out["degraded_rate"] > DEGRADED_ALERT:
        alerts.append(f"degraded replies {out['degraded_rate']} > {DEGRADED_ALERT}")
    if out["latency_ms"]["p95"] > P95_ALERT_MS:
        alerts.append(f"p95 latency {out['latency_ms']['p95']} ms > {P95_ALERT_MS}")
    out["alerts"] = alerts
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "monitoring.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    r = report(sys.argv[1] if len(sys.argv) > 1 else None)
    print(json.dumps(r, indent=2))
    sys.exit(1 if r["alerts"] else 0)
