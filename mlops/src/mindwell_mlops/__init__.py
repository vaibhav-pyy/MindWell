"""MLOps pipeline for MindWell's message risk-triage model."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
LABELS = ["none", "concern", "crisis"]


def load_params(path=None):
    with open(path or ROOT / "params.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)
