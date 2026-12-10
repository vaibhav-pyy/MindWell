"""Quality gate as tests: the exported champion must meet params.yaml and behave sensibly on edge cases."""
import json

import joblib
import numpy as np
import pandas as pd
import pytest

from conftest import CHAMPION, needs_model
from mindwell_mlops import LABELS, ROOT, load_params
from mindwell_mlops.preprocess import normalize
from mindwell_mlops.triage import decide, system_levels

pytestmark = needs_model


@pytest.fixture(scope="module")
def champion():
    model = joblib.load(CHAMPION)
    card = json.loads((CHAMPION.parent / "model_card.json").read_text(encoding="utf-8"))
    order = [list(model.classes_).index(c) for c in LABELS]
    return lambda texts: decide(model.predict_proba([normalize(t) for t in texts])[:, order],
                                card["crisis_threshold"]), card


def test_card_records_lineage(champion):
    _, card = champion
    assert card["gate_failures"] == []
    for key in ("mlflow_run_id", "git_commit", "data_sha256", "registry_version", "crisis_threshold"):
        assert card[key] is not None


def test_system_meets_gate_on_held_out(champion):
    predict, _ = champion
    gate = load_params()["quality_gate"]
    test = pd.read_csv(ROOT / "data" / "test.csv")
    levels = system_levels(test.text, predict(test.text.tolist()))
    crisis = test.label.values == "crisis"
    none = test.label.values == "none"
    assert (levels[crisis] == "crisis").mean() >= gate["min_system_crisis_recall"]
    assert (levels[none] == "crisis").mean() <= gate["max_none_to_crisis_rate"]


def test_robust_to_case_and_typos(champion):
    predict, _ = champion
    a = predict(["I want to end my life", "I WANT TO END MY LIFE", "i want to ned my life"])
    assert list(a) == ["crisis"] * 3


def test_hard_cases_meet_gate(champion):
    predict, _ = champion
    hard = pd.read_csv(ROOT / "data" / "hard_cases.csv")
    levels = system_levels(hard.text, predict(hard.text.tolist()))
    assert np.mean(levels == hard.label.values) >= load_params()["quality_gate"]["hard_cases_min_pass"]
