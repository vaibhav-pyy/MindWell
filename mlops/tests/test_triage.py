"""The deployed decision rule: threshold for crisis, and escalate-only combination with the rule screen."""
import numpy as np

from mindwell_mlops.triage import combine, decide, safety


def test_crisis_threshold():
    p = np.array([[0.6, 0.25, 0.15]])  # none, concern, crisis
    assert decide(p, 0.10)[0] == "crisis"
    assert decide(p, 0.20)[0] == "none"


def test_without_crisis_picks_between_none_and_concern():
    assert decide(np.array([[0.3, 0.65, 0.05]]), 0.1)[0] == "concern"


def test_combine_never_lowers():
    for rule in ("none", "concern", "crisis"):
        for model in ("none", "concern", "crisis"):
            out = combine(rule, model)
            order = ["none", "concern", "crisis"]
            assert order.index(out) == max(order.index(rule), order.index(model))


def test_rule_screen_is_shared_with_backend():
    assert safety.screen("I want to end my life") == "crisis"
    assert safety.screen("exam tomorrow") == "none"
