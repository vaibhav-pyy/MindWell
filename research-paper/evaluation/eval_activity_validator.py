"""Experiment 3 — acceptance of Gemini-generated activities by the backend safety validator.

Uses the production GeminiService configuration (thinking_level=low, retries, fallback model), the production
ACTIVITY prompt/schema and ai_validation.validate_activity. Raw outputs are saved so every rejection can be
inspected. Run from backend/:  python ../research-paper/evaluation/eval_activity_validator.py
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
from app.services import ai_validation, prompts  # noqa: E402
from app.services.gemini import AIUnavailable, get_ai, to_contents  # noqa: E402

REQUESTS = [
    ("I keep procrastinating on my lab report", 5, None),
    ("I feel anxious before presentations", 5, "breathing"),
    ("I can't stop scrolling my phone at night", 10, None),
    ("I feel low after getting my mid-sem marks", 5, "journal"),
    ("my mind races when I try to study", 3, None),
    ("I'm homesick in the hostel", 10, "journal"),
    ("I get headaches from staring at the screen all day", 5, "guided_steps"),
    ("I'm nervous about placement interviews next week", 15, None),
    ("I argued with my roommate and feel tense", 5, None),
    ("I don't know how to plan for five subjects", 20, "journal"),
]


def main():
    app = create_app()
    rows = []
    with app.app_context():
        for concern, minutes, pref in REQUESTS:
            text = f"Student's concern (their words): {concern}\nAvailable time: {minutes} minutes\nPreferred type: {pref or 'no preference'}"
            rec = {"concern": concern, "minutes": minutes, "preference": pref}
            try:
                raw = get_ai().generate_json(system_instruction=prompts.ACTIVITY_SYSTEM, contents=to_contents([("user", text)]),
                                             schema=prompts.ACTIVITY_SCHEMA, temperature=0.8, max_output_tokens=900)
                rec["raw"] = raw
                try:
                    spec = ai_validation.validate_activity(raw, minutes)
                    rec.update(accepted=True, title=spec["title"], kind=spec["kind"], duration=spec["duration_minutes"],
                               ai_suggested_xp=raw.get("suggested_xp"))
                except AIUnavailable:
                    rec["accepted"] = False
            except AIUnavailable as exc:
                rec.update(accepted=None, provider_error=exc.reason)
            rows.append(rec)
            print(concern[:40], "->", rec.get("accepted"), rec.get("title", rec.get("provider_error", "")))
            time.sleep(2)
    done = [r for r in rows if r["accepted"] is not None]
    summary = {"n_requests": len(rows), "n_completed": len(done), "accepted": sum(r["accepted"] for r in done),
               "rejected": sum(not r["accepted"] for r in done),
               "provider_errors": len(rows) - len(done),
               "ai_suggested_xp_values_ignored": [r.get("ai_suggested_xp") for r in done if r["accepted"]]}
    Path(__file__).with_name("results_activity_validator.json").write_text(
        json.dumps({"date": time.strftime("%Y-%m-%d"), "summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
