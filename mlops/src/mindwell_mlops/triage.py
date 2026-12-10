"""The deployed decision: MindWell's rule screen plus the model, combined escalate-only.

The rule screen is imported from the MindWell backend (backend/app/services/safety.py), so this service and the
chat app share one copy of the crisis phrases. The model may raise the level shown to a student; it never lowers it.
"""
import importlib.util
import os
from pathlib import Path

import numpy as np

from . import LABELS, ROOT

ORDER = {"none": 0, "concern": 1, "crisis": 2}


def _load_safety():
    path = Path(os.environ.get("MINDWELL_SAFETY_PY", ROOT.parent / "backend" / "app" / "services" / "safety.py"))
    spec = importlib.util.spec_from_file_location("mindwell_safety", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


safety = _load_safety()


def decide(proba, threshold):
    """Model level from class probabilities: crisis wins whenever P(crisis) reaches the tuned threshold."""
    proba = np.asarray(proba)
    i_crisis, i_concern = LABELS.index("crisis"), LABELS.index("concern")
    out = []
    for p in np.atleast_2d(proba):
        if p[i_crisis] >= threshold:
            out.append("crisis")
        else:
            q = p.copy()
            q[i_crisis] = -1
            out.append(LABELS[int(q.argmax())] if q[i_concern] >= 0 else "none")
    return np.array(out, dtype=object)


def combine(rule_level, model_level):
    return rule_level if ORDER[rule_level] >= ORDER[model_level] else model_level


def system_levels(raw_texts, model_levels):
    return np.array([combine(safety.screen(t), m) for t, m in zip(raw_texts, model_levels, strict=False)], dtype=object)
