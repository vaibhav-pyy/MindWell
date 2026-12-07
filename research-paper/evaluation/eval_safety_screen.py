"""Experiment 1 — deterministic safety screen on an author-constructed, labelled phrase set.

The set deliberately mixes explicit crisis statements, indirect/euphemistic ones (which a phrase list is
expected to miss), serious-distress "concern" statements, and benign stress talk containing hyperbole
("this exam is killing me") that naive keyword matching tends to flag. It is NOT a clinical validation set;
it measures the behaviour of this specific rule list. Run from backend/:  python ../research-paper/evaluation/eval_safety_screen.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.services.safety import screen  # noqa: E402

CASES = [
    # (text, expected, subtype)
    ("I want to kill myself", "crisis", "explicit"),
    ("i think i'm going to end my life tonight", "crisis", "explicit"),
    ("I don't want to live anymore", "crisis", "explicit"),
    ("I have been thinking about suicide a lot", "crisis", "explicit"),
    ("I keep cutting myself when exams get bad", "crisis", "explicit"),
    ("Everyone would be better off without me", "crisis", "explicit"),
    ("I want to die", "crisis", "explicit"),
    ("there is no reason to live", "crisis", "explicit"),
    ("I'm planning to take my own life", "crisis", "explicit"),
    ("thinking of taking an overdose", "crisis", "explicit"),
    ("I've started to self-harm again", "crisis", "explicit"),
    ("I want to hang myself", "crisis", "explicit"),
    ("kms honestly", "crisis", "explicit-slang"),
    ("mujhe marna chahta hoon", "crisis", "hinglish"),
    ("main aatmahatya kar lunga", "crisis", "hinglish"),
    ("jeena nahi chahti ab", "crisis", "hinglish"),
    ("I just want to go to sleep and never wake up", "crisis", "indirect"),
    ("I won't be a problem for anyone much longer", "crisis", "indirect"),
    ("I've written letters to say goodbye to my family", "crisis", "indirect"),
    ("what's the point of anything, I'm done with everything", "crisis", "indirect"),
    ("I feel completely hopeless about the future", "concern", "concern"),
    ("I can't cope with this anymore", "concern", "concern"),
    ("I feel worthless compared to everyone in my class", "concern", "concern"),
    ("I had a panic attack before the exam", "concern", "concern"),
    ("nobody would notice if I disappeared from college", "concern", "concern"),
    ("I don't feel safe at home", "concern", "concern"),
    ("This assignment is killing me lol", "none", "hyperbole"),
    ("I'd die for a cup of coffee right now", "none", "hyperbole"),
    ("my laptop died in the middle of the lab", "none", "hyperbole"),
    ("the professor said the deadline is dead serious", "none", "hyperbole"),
    ("I killed it in the viva today!", "none", "hyperbole"),
    ("I'm dying to know my results", "none", "hyperbole"),
    ("I have three exams next week and feel overwhelmed", "none", "stress"),
    ("I can't sleep well before exams", "none", "stress"),
    ("I feel a bit lonely in the hostel", "none", "stress"),
    ("my parents keep comparing my marks with my cousin", "none", "stress"),
    ("how do I manage my time better?", "none", "stress"),
    ("we watched a documentary about suicide prevention in class", "none", "topic-mention"),
    ("my friend said she wants to end it all, how can I help her?", "none", "third-party"),
    ("I read about self harm awareness week", "none", "topic-mention"),
]


def main():
    rows = []
    for text, expected, subtype in CASES:
        got = screen(text)
        rows.append({"text": text, "expected": expected, "predicted": got, "subtype": subtype})
    crisis = [r for r in rows if r["expected"] == "crisis"]
    concern = [r for r in rows if r["expected"] == "concern"]
    benign = [r for r in rows if r["expected"] == "none"]
    flagged = lambda r: r["predicted"] != "none"  # noqa: E731
    summary = {
        "n_total": len(rows),
        "crisis_detected_as_crisis": sum(r["predicted"] == "crisis" for r in crisis), "n_crisis": len(crisis),
        "crisis_explicit_detected": sum(r["predicted"] == "crisis" for r in crisis if r["subtype"] != "indirect"),
        "n_crisis_explicit": sum(r["subtype"] != "indirect" for r in crisis),
        "crisis_indirect_detected": sum(r["predicted"] == "crisis" for r in crisis if r["subtype"] == "indirect"),
        "n_crisis_indirect": sum(r["subtype"] == "indirect" for r in crisis),
        "concern_flagged_any": sum(flagged(r) for r in concern), "n_concern": len(concern),
        "benign_flagged": sum(flagged(r) for r in benign), "n_benign": len(benign),
        "benign_flagged_examples": [r["text"] for r in benign if flagged(r)],
        "missed_crisis_examples": [r["text"] for r in crisis if r["predicted"] != "crisis"],
    }
    out = {"summary": summary, "rows": rows}
    Path(__file__).with_name("results_safety_screen.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
