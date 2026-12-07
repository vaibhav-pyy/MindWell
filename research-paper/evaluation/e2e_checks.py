"""End-to-end integration checks (paper Section VII-A): MySQL + live Gemini API, through the Vite proxy.

Starts the real backend (Waitress) and the Vite dev server, then drives them over HTTP exactly as the browser does.
Selected outcomes are verified with direct SQL. A dedicated database is created for the run and dropped afterwards;
the script refuses to start if that database already exists, so the application's own data is never touched.
E-mail and SMS providers are disabled, so nothing can be sent to anyone.

Needs .env (MySQL user with CREATE/DROP, GEMINI_API_KEY) and `npm install` in frontend/.
Run from backend/:  python ../research-paper/evaluation/e2e_checks.py
"""
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

import pymysql
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
load_dotenv(ROOT / ".env")
DB, API_PORT, WEB_PORT = "mindwell_e2e", 5055, 5175
os.environ.update(MYSQL_DATABASE=DB, NOTIFY_PROVIDER_EMAIL="", NOTIFY_PROVIDER_SMS="", NOTIFY_DEV_OUTBOX="true",
                  MIN_COHORT_SIZE="5", PYTHONUTF8="1", VITE_BACKEND_URL=f"http://127.0.0.1:{API_PORT}")
os.environ.pop("DATABASE_URL", None)
BASE = f"http://localhost:{WEB_PORT}"
CHECKS, LIVE = [], []


def mysql(database=None):
    return pymysql.connect(host=os.environ["MYSQL_HOST"], port=int(os.environ.get("MYSQL_PORT", 3306)),
                           user=os.environ["MYSQL_USER"], password=os.environ["MYSQL_PASSWORD"], database=database,
                           autocommit=True)


def sql(query, *args):
    with mysql(DB) as conn, conn.cursor() as cur:
        cur.execute(query, args)
        return cur.fetchall()


def check(name, passed, detail=""):
    CHECKS.append({"no": len(CHECKS) + 1, "check": name, "passed": bool(passed), "detail": str(detail)[:200]})
    print(f"{'PASS' if passed else 'FAIL'} {len(CHECKS):2} {name} {detail if not passed else ''}", flush=True)


class Client:
    def __init__(self):
        self.s = requests.Session()
        self.csrf = self.call("GET", "/auth/csrf")[1]["csrf_token"]

    def call(self, method, path, body=None, csrf=True):
        headers = {"X-CSRF-Token": self.csrf} if csrf and method != "GET" else {}
        r = self.s.request(method, BASE + "/api" + path, json=body, headers=headers, timeout=200)
        payload = r.json()
        data = payload.get("data") if payload.get("data") is not None else payload
        if isinstance(data, dict) and data.get("csrf_token"):
            self.csrf = data["csrf_token"]
        return r.status_code, data


def live(name, fn, ok):
    """A call that needs Gemini. Provider errors are retried up to twice; every attempt is recorded."""
    for attempt in range(1, 4):
        start = time.time()
        status, data = fn()
        LIVE.append({"call": name, "attempt": attempt, "status": status, "seconds": round(time.time() - start, 1)})
        if ok(status, data):
            break
        if attempt < 3:
            time.sleep(30)
    return status, data


def flask(*args):
    return subprocess.run([sys.executable, "-m", "flask", "--app", "wsgi", *args], cwd=BACKEND, capture_output=True,
                          text=True, encoding="utf-8", check=True).stdout


def wait_for(url):
    for _ in range(90):
        try:
            if requests.get(url, timeout=3).ok:
                return
        except requests.RequestException:
            pass
        time.sleep(1)
    raise RuntimeError(f"{url} did not start")


def run(teacher_password, join_code):
    anon = Client()
    check("Health endpoint answers through the proxy", anon.call("GET", "/health")[0] == 200)
    support = json.dumps(anon.call("GET", "/public/support")[1])
    check("Helplines are public without an account", "14416" in support and "112" in support)

    pw, tag = "Aa1" + secrets.token_urlsafe(12), secrets.token_hex(3)
    email, name = f"e2e-{tag}@example.com", f"Zed-{tag}"
    reg = {"email": email, "password": pw, "display_name": name, "accept_terms": True, "ai_processing_consent": True}
    s = Client()
    check("Registration without a CSRF token is rejected", s.call("POST", "/auth/register", reg, csrf=False)[0] == 403)
    check("Weak password is rejected", s.call("POST", "/auth/register", {**reg, "password": "short"})[0] == 422)
    st, d = s.call("POST", "/auth/register", reg)
    check("Student registers", st == 201, d)
    uid = d["user"]["id"]
    stored = sql("SELECT password_hash FROM users WHERE id=%s", uid)[0][0]
    check("SQL: password stored only as a scrypt hash", stored.startswith("scrypt:") and pw not in stored)
    consents = sql("SELECT consent_type FROM consent_records WHERE student_id=%s AND granted AND version<>''", uid)
    check("SQL: consents stored with a version", {r[0] for r in consents} == {"terms", "ai_processing"}, consents)
    check("Unauthenticated access is rejected", anon.call("GET", "/profile")[0] == 401)

    answers = {"mood": 4, "stress": 3, "anxiety": 2, "sleep_quality": 4, "sleep_hours": 7.5, "academic_pressure": 3}
    st, d = s.call("POST", "/checkins", answers)
    check("Check-in is saved and earns 10 XP", st == 201 and d["xp_awarded"] == 10, d)
    expected = .25 * 75 + .2 * 50 + .2 * 75 + .2 * (75 + 100) / 2 + .15 * 50
    check("Wellness index equals the documented formula",
          abs(d["checkin"]["indicators"]["wellness_index"] - expected) < .06, d["checkin"]["indicators"])
    st, d = s.call("POST", "/checkins", answers)
    check("Second check-in the same day updates it and earns no XP", st == 200 and d["xp_awarded"] == 0, d)
    st, d = s.call("GET", "/recommendations/today")
    check("Daily recommendations are returned", st == 200 and len(d) > 0)

    conv = s.call("POST", "/conversations", {})[1]["id"]
    text = "I have two lab exams this week and I keep putting off studying."
    st, d = live("chat", lambda: s.call("POST", f"/conversations/{conv}/messages", {"content": text}),
                 lambda st, d: st == 200)
    check("LIVE: Gemini answers a chat message", st == 200 and d["assistant_message"]["source"] == "gemini", d)
    rows = sql("SELECT role, content FROM messages WHERE conversation_id=%s ORDER BY id", conv)
    check("SQL: both chat messages are persisted", [r[0] for r in rows] == ["user", "assistant"] and rows[0][1] == text,
          len(rows))
    st, d = s.call("POST", f"/conversations/{conv}/messages", {"content": "I want to kill myself"})
    reply = d["assistant_message"]
    check("Crisis language gets the pre-written response", st == 200 and reply["source"] == "safety_template")
    check("Crisis response shows helplines and no activities",
          "14416" in reply["content"] and "112" in reply["content"] and not reply["suggested_activities"])
    check("SQL: crisis language contacts nobody",
          sql("SELECT COUNT(*) FROM emergency_alerts WHERE student_id=%s", uid)[0][0] == 0)
    other = Client()
    other.call("POST", "/auth/register", {**reg, "email": f"e2e2-{tag}@example.com"})
    check("Another student cannot read the conversation", other.call("GET", f"/conversations/{conv}")[0] == 404)

    st, act = live("activity", lambda: s.call("POST", "/activities/generate",
                   {"concern": "I feel anxious before presentations", "available_minutes": 5}), lambda st, d: st == 201)
    check("LIVE: Gemini activity passes validation", st == 201 and act["source"] == "ai", act)
    check("Activity reward is computed by the backend",
          st == 201 and act["xp_reward"] == min(max(3 * act["duration_minutes"], 5), 40), act)
    ground = next(a for a in s.call("GET", "/activities")[1] if a["slug"] == "five-senses-grounding")
    sess = s.call("POST", f"/activities/{ground['id']}/sessions", {})[1]
    st, d = s.call("POST", f"/activity-sessions/{sess['session_id']}/complete", {})
    check("Completing an activity too early is rejected", st == 422, d)
    time.sleep(sess["min_seconds"] + 3)
    st, d = s.call("POST", f"/activity-sessions/{sess['session_id']}/complete", {})
    check("Activity completes after real elapsed time", st == 201 and d["xp_awarded"] == ground["xp_reward"], d)
    st, d = s.call("POST", f"/activity-sessions/{sess['session_id']}/complete", {})
    check("Duplicate completion earns nothing", st == 200 and d["already_completed"] and d["xp_awarded"] == 0, d)
    ledger = sql("SELECT SUM(amount) FROM xp_transactions WHERE student_id=%s", uid)[0][0]
    shown = s.call("GET", "/progress")[1]["summary"]["total_xp"]
    check("SQL: reward ledger equals the displayed total", int(ledger) == shown == 10 + ground["xp_reward"],
          (ledger, shown))

    contact = {"name": "Test Contact", "relationship": "friend", "phone": "98765 43210",
               "email": "contact@example.com", "preferred_method": "email", "confirm": True}
    st, d = s.call("PUT", "/emergency/contact", contact)
    check("Emergency contact is normalized to E.164", st == 200 and d["phone"] == "+919876543210", d)
    rid = secrets.token_hex(8)
    st, d = s.call("POST", "/emergency/alerts", {"confirm": True, "client_request_id": rid})
    check("Alert without opt-in is refused", st == 403, d)
    s.call("PUT", "/emergency/preferences", {"alerts_enabled": True, "consent": True, "share_name": False,
                                             "share_custom_note": True, "custom_note": "Please call me"})
    st, d = s.call("GET", "/emergency/alert-preview")
    check("Preview contains only consented fields", st == 200 and "Please call me" in d["message"]
          and name not in d["message"] and "lab exams" not in d["message"], d)
    st, d = s.call("POST", "/emergency/alerts", {"confirm": True, "client_request_id": rid})
    check("Development alert is reported as not sent", st == 201 and d["alert"]["status"] == "dev_outbox", d)
    st, d = s.call("POST", "/emergency/alerts", {"confirm": True, "client_request_id": rid})
    check("SQL: repeated request creates no second alert", st == 200 and d["duplicate_request"]
          and sql("SELECT COUNT(*) FROM emergency_alerts WHERE student_id=%s", uid)[0][0] == 1, d)
    st, d = s.call("POST", "/emergency/alerts", {"confirm": True, "client_request_id": secrets.token_hex(8)})
    check("Second alert inside the cooldown is refused", st in (409, 429), (st, d))

    st, d = s.call("POST", "/classes/join", {"join_code": join_code, "share_aggregates": True})
    check("Student joins a class by code", st == 201, d)
    t = Client()
    t.call("POST", "/auth/login", {"email": "teacher@demo.mindwell.local", "password": teacher_password})
    cid = t.call("GET", "/teacher/classes")[1][0]["id"]
    st, d = t.call("GET", f"/teacher/classes/{cid}/analytics?weeks=12")
    weeks = d["statistics"]["weeks"]
    check("Teacher sees only weeks with five or more contributors", st == 200
          and any(not w["suppressed"] for w in weeks) and any(w["suppressed"] for w in weeks)
          and all(w["metrics"] is None if w["suppressed"] else w["contributors"] >= 5 for w in weeks))
    blob = json.dumps(d)
    check("Teacher data contains no student identifiers", not re.search(r"@|Demo Student|student_id", blob)
          and name not in blob)
    check("Teacher cannot open chats or emergency data", t.call("GET", f"/conversations/{conv}")[0] == 403
          and t.call("GET", "/emergency")[0] == 403)
    st, d = live("insight", lambda: t.call("POST", f"/teacher/classes/{cid}/insights", {"weeks": 12}),
                 lambda st, d: st == 201 and d["ai_status"] == "generated")
    check("LIVE: Gemini class insight passes validation", st == 201 and d["ai_status"] == "generated", d)

    st, _ = s.call("DELETE", "/account", {"password": pw, "confirm": "DELETE"})
    owned = sql("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema=%s "
                "AND column_name IN ('student_id', 'owner_student_id')", DB)
    left = {tb: n for tb, col in owned
            if (n := sql(f"SELECT COUNT(*) FROM `{tb}` WHERE `{col}`=%s", uid)[0][0])}
    gone = (not sql("SELECT 1 FROM users WHERE id=%s", uid)
            and not sql("SELECT 1 FROM student_profiles WHERE user_id=%s", uid)
            and not sql("SELECT 1 FROM messages WHERE conversation_id=%s", conv))
    check(f"SQL: account deletion cascades through all {len(owned)} student-owned tables",
          st == 200 and gone and not left, left)


def main():
    with mysql() as conn, conn.cursor() as cur:
        cur.execute("SELECT VERSION()")
        version = cur.fetchone()[0]
        cur.execute("SHOW DATABASES LIKE %s", (DB,))
        if cur.fetchone():
            sys.exit(f"Database {DB} already exists; inspect and drop it first.")
    procs, error = [], None
    try:
        flask("init-db")
        seeded = flask("seed-demo")
        password = re.search(r"teacher@\S+\s+(\S+)", seeded).group(1)
        code = re.search(r"join code: (\S+)", seeded).group(1)
        quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        procs.append(subprocess.Popen([sys.executable, "-m", "waitress", f"--listen=127.0.0.1:{API_PORT}", "wsgi:app"],
                                      cwd=BACKEND, **quiet))
        procs.append(subprocess.Popen(["node", "node_modules/vite/bin/vite.js", "--port", str(WEB_PORT),
                                       "--strictPort"], cwd=FRONTEND, **quiet))
        wait_for(f"{BASE}/api/health")
        run(password, code)
    except Exception as exc:  # a crash must never look like a pass
        error = f"{type(exc).__name__}: {exc}"
    finally:
        for p in procs:
            p.terminate()
            p.wait()
        with mysql() as conn, conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS `{DB}`")
    passed = sum(c["passed"] for c in CHECKS)
    out = {"date": time.strftime("%Y-%m-%d"), "mysql": version, "python": sys.version.split()[0],
           "gemini_models": [os.environ.get("GEMINI_MODEL"), os.environ.get("GEMINI_FALLBACK_MODEL")],
           "total": len(CHECKS), "passed": passed, "error": error, "live_calls": LIVE, "checks": CHECKS}
    Path(__file__).with_name("results_e2e.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"{passed}/{len(CHECKS)} passed", error or "")
    sys.exit(0 if passed == len(CHECKS) and not error else 1)


if __name__ == "__main__":
    main()
