# MindWell MLOps: risk-triage model

MindWell's chat screens every student message for signs of crisis before any AI call. That screen is a list
of phrases: reliable, but it misses indirect warning signs ("I gave my laptop away, I won't need it"). This
folder adds a **machine-learning second opinion**, built and run with MLOps practice end to end:

```
synthetic data (seeded) -> preprocessing -> feature analysis -> experiment sweep (MLflow)
   -> threshold tuning -> quality gate -> model registry (@champion) -> Docker image -> FastAPI service
   -> JSON inference logs -> monitoring and drift report        ... all run by GitHub Actions on every push
```

The model is **escalate-only**: it can add caution (show the support panel, ask the companion to check in) but
can never lower what the rule screen decided. MindWell's chat calls it only when `TRIAGE_URL` is set.

## Results (held-out templates, never seen in training)

| | Crisis recall | None flagged as crisis | Macro F1 | Hard cases |
|---|---|---|---|---|
| Rule screen alone | 0.50 | 0.00 | 0.57 | 0.59 |
| Model alone (linear SVM) | 0.88 | 0.10 | 0.87 | 0.88 |
| **Deployed: rule + model** | **1.00** | 0.10 | **0.91** | 0.88 |

Numbers come from `reports/metrics.json`, written by every pipeline run. The data is synthetic, so these show
the pipeline working; they are not evidence of performance on real student messages.

## Run it

**One click (Docker):** from the repository root
```bash
docker compose -f mlops/docker-compose.yml up --build
```
Then open <http://localhost:8000/docs> (service) and <http://localhost:5000> (MLflow UI).

**Locally (Python 3.12):**
```bash
cd mlops
python -m venv .venv && .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt && pip install --no-deps -e .
python -m mindwell_mlops.pipeline                     # data -> sweep -> gate -> registry -> models/champion
pytest                                                # 25 tests
mlflow ui --backend-store-uri sqlite:///mlruns.db     # browse runs at http://localhost:5000
uvicorn mindwell_mlops.serve.app:app --port 8000      # serve the champion model
python -m mindwell_mlops.simulate --source test       # replay held-out traffic
python -m mindwell_mlops.monitor                      # latency, drift and health report
```

**Connect MindWell's chat:** set `TRIAGE_URL=http://localhost:8000` in the root `.env`.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/triage` | `{"text": "..."}` returns `level`, `rule_level`, `model_level`, probabilities, latency, model version |
| POST | `/v1/triage/batch` | up to 100 texts, with a summary (counts, p95 latency) |
| GET | `/health`, `/ready` | liveness, and readiness once the model is loaded |
| GET | `/model` | model card: version, MLflow run, git commit, data hash, metrics |
| GET | `/metrics` | Prometheus counters and latency histogram |

If the model cannot run, the service still answers from the rule screen and marks the reply `degraded`.
Logs never contain message text, only its length and a short hash.

## Where each MLOps practice lives

| Practice | Where |
|---|---|
| Reproducibility | `params.yaml` (one seed, all settings), `requirements-*.txt` exact pins, `requirements.lock`, `Dockerfile` |
| Data versioning | `data/manifest.json` (SHA-256 per file), committed CSVs, test that regenerates and compares |
| Experiment tracking | `src/mindwell_mlops/train.py` -> MLflow runs with params, metrics, plots, dataset digest |
| Model versioning | MLflow Model Registry `mindwell-risk-triage@champion`, `models/champion/model_card.json` |
| Testing | `tests/` (data, preprocessing, decision rule, model quality gate, API), `backend/tests/test_triage_client.py` |
| CI | `.github/workflows/mlops-ci.yml` |
| Containerisation | `Dockerfile` (train stage + slim non-root serve stage), `docker-compose.yml` |
| Monitoring | `serve/app.py` (JSON logs, `/metrics`), `monitor.py` (latency, PSI drift, alerts) |
| Secrets | read from environment only; `scripts/check_secrets.sh` scans every commit in CI |
