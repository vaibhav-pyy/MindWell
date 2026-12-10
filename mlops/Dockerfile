# syntax=docker/dockerfile:1
# Stage 1 runs the whole pipeline, so the image always holds a model that was trained from the committed
# data with pinned libraries and that passed the quality gate. A failed gate fails the build.
FROM python:3.12-slim AS train
ENV PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app/mlops
COPY mlops/requirements-serve.txt mlops/requirements-train.txt ./
RUN pip install -r requirements-train.txt
COPY backend/app/services/safety.py /app/backend/app/services/safety.py
COPY mlops/pyproject.toml mlops/params.yaml ./
COPY mlops/src ./src
COPY mlops/data ./data
RUN pip install --no-deps -e .
ARG GIT_COMMIT=unknown
ENV GITHUB_SHA=${GIT_COMMIT} GIT_PYTHON_REFRESH=quiet
RUN python -m mindwell_mlops.pipeline

# Stage 2: small runtime image with only the serving dependencies, running as a non-root user.
FROM python:3.12-slim AS serve
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MODEL_DIR=/app/mlops/models/champion LOG_DIR=/app/mlops/logs
WORKDIR /app/mlops
COPY mlops/requirements-serve.txt ./
RUN pip install -r requirements-serve.txt && useradd --create-home --uid 10001 triage
COPY backend/app/services/safety.py /app/backend/app/services/safety.py
COPY mlops/pyproject.toml mlops/params.yaml ./
COPY mlops/src ./src
COPY mlops/data/train.csv ./data/train.csv
COPY --from=train /app/mlops/models/champion ./models/champion
RUN pip install --no-deps -e . && mkdir -p logs && chown -R triage logs
USER triage
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=2)"
# One worker per container keeps /metrics exact (Prometheus counters are per process); scale with replicas.
CMD ["uvicorn", "mindwell_mlops.serve.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
