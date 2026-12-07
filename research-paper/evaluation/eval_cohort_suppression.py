"""Experiment 4 — effect of the minimum-cohort threshold k on what a teacher can see.

Runs the production aggregation (services/analytics.class_statistics) over the SYNTHETIC demo class created by
`flask seed-demo` (8 students, ~55% daily check-in probability) for k in {3, 5, 8, 10}.
Run from backend/:  python ../research-paper/evaluation/eval_cohort_suppression.py
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")
from app import create_app  # noqa: E402
from app.models import Classroom  # noqa: E402
from app.services import analytics  # noqa: E402


def main():
    app = create_app()
    out = {"date": time.strftime("%Y-%m-%d"), "data": "synthetic demo class (flask seed-demo)", "by_k": {}}
    with app.app_context():
        klass = Classroom.query.filter(Classroom.name.like("DEMO%")).first()
        for k in (3, 5, 8, 10):
            app.config["MIN_COHORT_SIZE"] = k
            stats = analytics.class_statistics(klass, 12)
            weeks = stats["weeks"]
            visible = [w for w in weeks if not w["suppressed"]]
            out["by_k"][k] = {
                "sufficient_data": stats["sufficient_data"],
                "weeks_in_period": len(weeks) if weeks else 12,
                "weeks_visible": len(visible),
                "weeks_suppressed": (len(weeks) - len(visible)) if weeks else 12,
                "contributors_per_visible_week": [w["contributors"] for w in visible],
                "stressor_breakdowns_shown": sum(bool(w["stressors_pct"]) for w in visible),
            }
            print(k, out["by_k"][k])
        app.config["MIN_COHORT_SIZE"] = 5
        stats = analytics.class_statistics(klass, 12)
        out["series_k5"] = [{"week": w["week_start"], "suppressed": w["suppressed"],
                             "metrics": w["metrics"], "participation_pct": w["participation"]["participation_pct"]}
                            for w in stats["weeks"]]
        out["rule_observations_k5"] = analytics.rule_based_observations(stats)
    Path(__file__).with_name("results_cohort_suppression.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
