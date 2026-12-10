"""Send batches of messages to a running service and record a run summary (inference evidence and cost).

  python -m mindwell_mlops.simulate --url http://localhost:8000 --source test      # held-out messages
  python -m mindwell_mlops.simulate --url http://localhost:8000 --source drifted   # long, unusual messages

Writes reports/simulation_<source>.json with success rate, latency, level counts and the service's memory use.
"""
import argparse
import json
import random
import time

import pandas as pd
import requests

from . import ROOT


def messages(source, n, seed=7):
    r = random.Random(seed)
    test = pd.read_csv(ROOT / "data" / "test.csv").text.tolist()
    if source == "test":
        return r.sample(test, min(n, len(test)))
    # Drifted traffic: several messages pasted together, as if students wrote long journal entries.
    return [" ".join(r.sample(test, 6)) for _ in range(n)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--source", choices=["test", "drifted"], default="test")
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--batch", type=int, default=50)
    a = ap.parse_args()
    msgs = messages(a.source, a.n)
    ok = failed = 0
    levels, lat, t0 = {}, [], time.perf_counter()
    for i in range(0, len(msgs), a.batch):
        for attempt in range(3):  # retry with backoff on transient errors
            try:
                resp = requests.post(f"{a.url}/v1/triage/batch", json={"texts": msgs[i:i + a.batch]}, timeout=10)
                resp.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 2:
                    failed += len(msgs[i:i + a.batch])
                    resp = None
                    break
                time.sleep(0.5 * 2 ** attempt)
        if resp is not None:
            for res in resp.json()["results"]:
                ok += 1
                levels[res["level"]] = levels.get(res["level"], 0) + 1
                lat.append(res["latency_ms"])
    wall = time.perf_counter() - t0
    mem = next((line.split()[1] for line in requests.get(f"{a.url}/metrics", timeout=5).text.splitlines()
                if line.startswith("process_resident_memory_bytes")), None)
    s = pd.Series(lat)
    summary = {"source": a.source, "sent": len(msgs), "succeeded": ok, "failed": failed,
               "success_rate": round(ok / max(len(msgs), 1), 4), "levels": levels,
               "latency_ms": {"mean": round(s.mean(), 3), "p95": round(s.quantile(.95), 3)},
               "wall_seconds": round(wall, 2), "throughput_msgs_per_s": round(ok / wall, 1),
               "service_memory_mb": round(float(mem) / 2**20, 1) if mem else "n/a (not on Linux)",
               "cost_note": "CPU only, no GPU or paid API call per message"}
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / f"simulation_{a.source}.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
