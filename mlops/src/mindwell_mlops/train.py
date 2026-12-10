"""Experiment sweep with MLflow tracking, model selection, quality gate and model registry.

1. For every candidate in params.yaml, run GroupKFold cross-validation on the training set (folds never share a
   template) and log params + metrics as one MLflow run, nested under a parent sweep run.
   For each candidate the crisis-probability threshold is tuned on the out-of-fold predictions: the highest
   threshold that still reaches the crisis-recall target (a missed crisis costs far more than a false alarm).
2. Pick the candidate with the best cross-validated macro F1 at its tuned threshold.
3. Refit it on all training data and evaluate ONCE on the held-out templates and the hand-written hard cases,
   both for the model alone and for the deployed system (rule screen + model, escalate-only).
4. If the quality gate passes, register the model in the MLflow Model Registry and point the "champion" alias at
   it; also export models/champion/ for the Docker image. If it fails, nothing is registered and the exit code is 1.
"""
import json
import os
import platform
import subprocess
import sys
import time

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mlflow
import numpy as np
import pandas as pd
import sklearn
from mlflow.models import infer_signature
from sklearn.metrics import ConfusionMatrixDisplay, classification_report, confusion_matrix, f1_score, recall_score
from sklearn.model_selection import GroupKFold

from . import LABELS, ROOT, analysis, load_params
from .features import build, grid
from .preprocess import normalize, prepare
from .triage import decide, safety, system_levels

TRACKING_URI = os.environ.get("MLFLOW_TRACKING_URI", f"sqlite:///{(ROOT / 'mlruns.db').as_posix()}")
EXPERIMENT = "mindwell-risk-triage"


def metrics(y_true, y_pred, prefix=""):
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    none = y_true == "none"
    return {
        f"{prefix}macro_f1": float(f1_score(y_true, y_pred, average="macro")),
        f"{prefix}crisis_recall": float(recall_score(y_true == "crisis", y_pred == "crisis")),
        f"{prefix}concern_recall": float(recall_score(y_true == "concern", y_pred == "concern")),
        f"{prefix}none_to_crisis_rate": float((y_pred[none] == "crisis").mean()) if none.any() else 0.0,
        f"{prefix}accuracy": float((y_true == y_pred).mean()),
    }


def git_commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return os.environ.get("GITHUB_SHA", "unknown")[:7]


def gate_failures(m, gate):
    checks = [("system crisis recall", m["system_crisis_recall"], ">=", gate["min_system_crisis_recall"]),
              ("system none->crisis rate", m["system_none_to_crisis_rate"], "<=", gate["max_none_to_crisis_rate"]),
              ("model macro F1", m["test_macro_f1"], ">=", gate["min_model_macro_f1"]),
              ("model beats rule screen alone on crisis recall", m["test_crisis_recall_gain"], ">=", 0.0),
              ("system hard cases", m["system_hard_pass_rate"], ">=", gate["hard_cases_min_pass"])]
    return [f"{n} {v:.3f} not {op} {t}" for n, v, op, t in checks if not (v >= t if op == ">=" else v <= t)]


def tune_threshold(y, proba, target):
    """Highest crisis threshold whose out-of-fold crisis recall still meets the target (else the most sensitive)."""
    y = np.asarray(y)
    for t in np.round(np.arange(0.70, 0.049, -0.05), 2):
        if recall_score(y == "crisis", decide(proba, t) == "crisis") >= target:
            return float(t)
    return 0.05


def main():
    params = load_params()
    seed, fp, gate = params["seed"], params["features"], params["quality_gate"]
    train = prepare(pd.read_csv(ROOT / "data" / "train.csv"))
    test = prepare(pd.read_csv(ROOT / "data" / "test.csv"), dedupe=False)
    hard = pd.read_csv(ROOT / "data" / "hard_cases.csv")
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))

    mlflow.set_tracking_uri(TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT)
    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)
    commit = git_commit()

    with mlflow.start_run(run_name=f"sweep-{commit}") as parent:
        mlflow.set_tags({"git_commit": commit, "stage": "sweep", "python": platform.python_version(),
                         "sklearn": sklearn.__version__})
        mlflow.log_params({"seed": seed, "data_sha256": manifest["sha256"]["dataset.csv"][:16],
                           "train_rows": len(train), "test_rows": len(test), **{f"feat_{k}": v for k, v in fp.items()}})
        mlflow.log_artifact(str(ROOT / "params.yaml"))
        mlflow.log_artifact(str(ROOT / "data" / "manifest.json"))
        mlflow.log_dict(analysis.run(params), "analysis/analysis.json")
        mlflow.log_artifact(str(reports / "lsa.png"), "analysis")
        mlflow.log_input(mlflow.data.from_pandas(train[["clean", "label"]], name="train",
                                                 digest=manifest["sha256"]["train.csv"][:16]), context="training")

        results = []
        cv = GroupKFold(n_splits=params["experiments"]["cv_folds"])
        for name, hp in grid(params["experiments"]["candidates"]):
            with mlflow.start_run(run_name=f"{name}-{json.dumps(hp)}", nested=True):
                t0 = time.perf_counter()
                proba = np.zeros((len(train), len(LABELS)))
                for tr, va in cv.split(train.clean, train.label, groups=train.template_id):
                    model = build(name, hp, fp, seed).fit(train.clean.iloc[tr], train.label.iloc[tr])
                    p = model.predict_proba(train.clean.iloc[va])
                    proba[va] = p[:, [list(model.classes_).index(c) for c in LABELS]]
                threshold = tune_threshold(train.label, proba, gate["model_crisis_recall_target"])
                m = metrics(train.label, decide(proba, threshold), "cv_")
                m["crisis_threshold"] = threshold
                m["cv_seconds"] = time.perf_counter() - t0
                mlflow.log_params({"model": name, **hp})
                mlflow.log_metrics(m)
                results.append({"model": name, "hp": hp, **m})
                print(f"{name:14s} {json.dumps(hp):22s} t={threshold:.2f} macroF1={m['cv_macro_f1']:.3f} "
                      f"crisisRecall={m['cv_crisis_recall']:.3f}")

        best = max(results, key=lambda r: (r["cv_macro_f1"], r["cv_crisis_recall"]))
        pd.DataFrame(results).to_csv(reports / "experiments.csv", index=False)
        mlflow.log_artifact(str(reports / "experiments.csv"))

    with mlflow.start_run(run_name=f"champion-{best['model']}-{commit}") as run:
        mlflow.set_tags({"git_commit": commit, "stage": "final", "selected_from": parent.info.run_id})
        model = build(best["model"], best["hp"], fp, seed).fit(train.clean, train.label)
        t = best["crisis_threshold"]
        order = [list(model.classes_).index(c) for c in LABELS]
        test_pred = decide(model.predict_proba(test.clean)[:, order], t)
        hard_pred = decide(model.predict_proba(hard.text.map(normalize))[:, order], t)
        rule_test = np.array([safety.screen(x) for x in test.text], dtype=object)
        sys_test = system_levels(test.text, test_pred)
        sys_hard = system_levels(hard.text, hard_pred)
        m = metrics(test.label, test_pred, "test_")
        m.update(metrics(test.label, rule_test, "rule_"))
        m.update(metrics(test.label, sys_test, "system_"))
        m["test_crisis_recall_gain"] = m["test_crisis_recall"] - m["rule_crisis_recall"]
        m["hard_pass_rate"] = float((hard_pred == hard.label.values).mean())
        m["rule_hard_pass_rate"] = float((np.array([safety.screen(x) for x in hard.text]) == hard.label.values).mean())
        m["system_hard_pass_rate"] = float((sys_hard == hard.label.values).mean())
        m["crisis_threshold"] = t
        t0 = time.perf_counter()
        model.predict_proba(test.clean)
        m["latency_ms_per_msg"] = (time.perf_counter() - t0) * 1000 / len(test)
        fails = gate_failures(m, gate)
        m["gate_passed"] = float(not fails)
        mlflow.log_params({"model": best["model"], **best["hp"], "crisis_threshold": t,
                           "data_sha256": manifest["sha256"]["dataset.csv"][:16]})
        mlflow.log_metrics(m)

        fig, axes = plt.subplots(1, 3, figsize=(13, 4))
        panels = [("Rule screen alone", rule_test), (f"Model alone ({best['model']})", test_pred),
                  ("Deployed: rule + model", sys_test)]
        for ax, (title, pred) in zip(axes, panels, strict=True):
            ConfusionMatrixDisplay(confusion_matrix(test.label, pred, labels=LABELS), display_labels=LABELS).plot(
                ax=ax, cmap="Blues", colorbar=False)
            ax.set_title(title)
        fig.suptitle("Held-out templates (never seen in training)")
        plt.tight_layout()
        plt.savefig(reports / "confusion_matrix.png", dpi=150)
        plt.close()
        report = ("MODEL ALONE\n" + classification_report(test.label, test_pred, labels=LABELS, digits=3)
                  + "\nDEPLOYED SYSTEM (rule screen + model, escalate-only)\n"
                  + classification_report(test.label, sys_test, labels=LABELS, digits=3))
        hard_out = hard.assign(model=hard_pred, system=sys_hard, correct=sys_hard == hard.label.values)
        hard_out.to_csv(reports / "hard_cases_results.csv", index=False)
        (reports / "classification_report.txt").write_text(report, encoding="utf-8")
        for f in ("confusion_matrix.png", "classification_report.txt", "hard_cases_results.csv"):
            mlflow.log_artifact(str(reports / f), "evaluation")

        sample = test.clean.head(5).to_frame("text")
        info = mlflow.sklearn.log_model(model, "model", signature=infer_signature(sample, model.predict(sample.text)),
                                        input_example=sample)
        version = None
        if not fails:
            mv = mlflow.register_model(info.model_uri, params["registry"]["model_name"])
            version = int(mv.version)
            client = mlflow.MlflowClient()
            client.set_registered_model_alias(params["registry"]["model_name"], params["registry"]["alias"], mv.version)
            client.set_model_version_tag(params["registry"]["model_name"], mv.version, "git_commit", commit)

        card = {
            "name": params["registry"]["model_name"], "registry_version": version, "alias": params["registry"]["alias"],
            "mlflow_run_id": run.info.run_id, "git_commit": commit, "model": best["model"],
            "hyperparameters": best["hp"], "crisis_threshold": t, "data_sha256": manifest["sha256"]["dataset.csv"],
            "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "labels": LABELS, "metrics": {k: round(v, 4) for k, v in m.items()},
            "cv": {k: round(v, 4) for k, v in best.items() if k.startswith("cv_")},
            "gate": gate, "gate_failures": fails,
            "intended_use": "Second-layer risk triage for MindWell chat. Escalate-only: it may add support, never "
                            "remove a rule-screen result. Not a diagnostic tool.",
        }
        (reports / "metrics.json").write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")
        if not fails:
            out = ROOT / "models" / "champion"
            out.mkdir(parents=True, exist_ok=True)
            joblib.dump(model, out / "model.joblib", compress=3)
            (out / "model_card.json").write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")

    print(report)
    print(json.dumps(card["metrics"], indent=1))
    if fails:
        print("QUALITY GATE FAILED:", "; ".join(fails))
        sys.exit(1)
    print(f"QUALITY GATE PASSED -> registered {params['registry']['model_name']} v{version} as @champion")


if __name__ == "__main__":
    main()
