# Evaluation scripts and raw results

Run from `backend/` with the project virtualenv, e.g. `python ../research-paper/evaluation/eval_safety_screen.py`.

| Paper section | Script | Raw results | Needs |
|---|---|---|---|
| VII-A, automated tests | `backend/tests/` (`python -m pytest -q`, 83 tests) | - | nothing |
| VII-A, end-to-end checks | `e2e_checks.py` (36 checks) | `results_e2e.json` | MySQL 8, `GEMINI_API_KEY`, `npm install` in `frontend/` |
| VII-B, Experiment 1 | `eval_safety_screen.py` | `results_safety_screen.json` | nothing |
| VII-C, Experiment 2 | `eval_gemini_structured.py` | `results_gemini_structured.json` | `GEMINI_API_KEY` |
| VII-D, Experiment 3 | `eval_activity_validator.py` | none: the systematic run was not completed (API quota) | `GEMINI_API_KEY` |
| VII-E, Experiment 4 | `eval_cohort_suppression.py` | `results_cohort_suppression.json` | MySQL with `flask seed-demo` data |
| VII-E, Fig. 5 | Eq. (7), binomial model | `results_visibility_model.json` | - |

Experiments were run on 2026-10-24. The end-to-end script was rewritten and rerun on 2026-12-07; the original
October script was not kept. Live results depend on the model version and date.
