"""Dataset: reproducible, large enough, balanced as configured, and split without template leakage."""
import json

import pandas as pd

from mindwell_mlops import LABELS, ROOT, load_params
from mindwell_mlops.data_gen import generate, split


def test_same_seed_same_data():
    p = load_params()
    assert generate(p).equals(generate(p))


def test_size_and_classes_match_params():
    p = load_params()
    df = generate(p)
    assert len(df) >= 1000
    assert df.label.value_counts().to_dict() == p["data"]["per_class"]
    assert set(df.label) == set(LABELS)


def test_split_is_template_disjoint():
    p = load_params()
    train, test = split(generate(p), p)
    assert not set(train.template_id) & set(test.template_id)
    assert set(test.label) == set(LABELS)  # every class is tested


def test_committed_data_matches_generator():
    """The CSVs in git are exactly what the generator produces: data versioned by code + seed + hash."""
    p = load_params()
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
    committed = pd.read_csv(ROOT / "data" / "dataset.csv")
    assert committed.equals(generate(p))
    assert manifest["rows"]["dataset.csv"] == len(committed)


def test_hard_cases_are_not_in_training_data():
    hard = pd.read_csv(ROOT / "data" / "hard_cases.csv")
    train = pd.read_csv(ROOT / "data" / "train.csv")
    assert not set(hard.text.str.lower()) & set(train.text.str.lower())
