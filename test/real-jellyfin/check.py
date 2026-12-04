"""Drive LomboIdle against a throwaway Jellyfin (started by run.sh): report, warn, disable, the cap, the guard,
snooze, and an idle administrator that is never touched. Prints one [ ok ]/[FAIL] line per check; exit 1 on a FAIL.

Idle accounts are made two ways: by writing old LastActivityDate values into the stopped container's database
(what a real idle account looks like), and by never-active accounts with an old first_seen in the state file.
"""

import contextlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from lombo_idle.cli import main

SCRATCH = Path(os.environ["LF_SCRATCH"])
BASE = f"http://127.0.0.1:{os.environ.get('LF_PORT', '18104')}"
AUTH = 'MediaBrowser Client="lf", Device="lf", DeviceId="lf-idle-{dev}", Version="1"'
STATE = SCRATCH / "data" / "state.json"
DAY = 86400
failures = 0


def call(method: str, path: str, body: Any = None, token: str | None = None, dev: str = "admin") -> Any:
    headers = {"Content-Type": "application/json", "Authorization": AUTH.format(dev=dev)}
    if token:
        headers["Authorization"] += f', Token="{token}"'
    data = json.dumps(body).encode() if body is not None else None
    for _ in range(60):
        req = urllib.request.Request(BASE + path, method=method, headers=headers, data=data)  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310
                text = r.read().decode()
            break
        except urllib.error.HTTPError as e:
            if e.code != 503:  # 503: still starting up
                raise
        except (ConnectionError, urllib.error.URLError):
            pass  # dropped connections while Jellyfin finishes starting
        time.sleep(2)
    return json.loads(text) if text.strip().startswith(("{", "[")) else text


def wait_up() -> None:
    for _ in range(120):
        try:
            call("GET", "/System/Info/Public")
            return
        except (urllib.error.URLError, OSError):
            time.sleep(2)
    sys.exit("[FAIL] Jellyfin did not start")


def login(name: str, pw: str) -> str:
    return str(call("POST", "/Users/AuthenticateByName", {"Username": name, "Pw": pw}, dev=name)["AccessToken"])


def check(label: str, ok: bool, detail: str = "") -> None:
    global failures
    failures += not ok
    print(f"[{' ok ' if ok else 'FAIL'}] {label}" + (f": {detail}" if detail and not ok else ""))


def ago(days: int) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S.0000000")


class Hook:
    def __init__(self) -> None:
        self.messages: list[str] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                outer.messages.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))["content"])
                self.send_response(204)
                self.end_headers()

            def log_message(self, *a: Any) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}/hook"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


def app(env: dict[str, str], *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        rc = main(list(argv), env)
    return rc, out.getvalue()


# --- set up Jellyfin: wizard, key, accounts -----------------------------------------------------------------
wait_up()
call(
    "POST",
    "/Startup/Configuration",
    {"UICulture": "en-US", "MetadataCountryCode": "US", "PreferredMetadataLanguage": "en"},
)
call("GET", "/Startup/User")
call("POST", "/Startup/User", {"Name": "admin", "Password": "lf-test-pass"})
call("POST", "/Startup/RemoteAccess", {"EnableRemoteAccess": False, "EnableAutomaticPortMapping": False})
call("POST", "/Startup/Complete")
tok = login("admin", "lf-test-pass")
call("POST", "/Auth/Keys?app=lf-idle", token=tok)
key = call("GET", "/Auth/Keys", token=tok)["Items"][0]["AccessToken"]
(SCRATCH / "key").write_text(key)
ids: dict[str, str] = {}
for name in ["sam", "alex", "kim", "lee", "pat", "max", "jo", "newbie", "oldtimer", "kiosk", "boss2"]:
    ids[name] = call("POST", "/Users/New", {"Name": name, "Password": "pw"}, tok)["Id"]
boss = call("GET", f"/Users/{ids['boss2']}", token=tok)["Policy"]
call("POST", f"/Users/{ids['boss2']}/Policy", {**boss, "IsAdministrator": True}, tok)
for name in ["pat", "max", "jo"]:
    login(name, "pw")  # a sign-in sets LastActivityDate and LastLoginDate to now

# Old activity dates, written while Jellyfin is stopped (it keeps users in memory while running).
subprocess.run(["docker", "stop", "lf-idle-jellyfin"], check=True, capture_output=True)  # noqa: S607
db = sqlite3.connect(SCRATCH / "jf" / "config" / "data" / "jellyfin.db")
for name, days in {"sam": 200, "alex": 150, "kim": 120, "lee": 55, "kiosk": 300, "boss2": 400}.items():
    db.execute("UPDATE Users SET LastActivityDate = ? WHERE Username = ?", (ago(days), name))
db.commit()
db.close()
subprocess.run(["docker", "start", "lf-idle-jellyfin"], check=True, capture_output=True)  # noqa: S607
wait_up()
tok = login("admin", "lf-test-pass")

# oldtimer never signed in; this app "first saw" it 100 days ago. newbie never signed in and was never seen.
STATE.parent.mkdir(parents=True, exist_ok=True)
STATE.write_text(
    json.dumps({"first_seen": {ids["oldtimer"]: (datetime.now(UTC) - timedelta(days=100)).date().isoformat()}})
)
users = {u["Name"]: u for u in call("GET", "/Users", token=tok)}
check(
    "Jellyfin returns the written LastActivityDate",
    users["sam"]["LastActivityDate"].startswith(ago(200)[:10]),
    str(users["sam"].get("LastActivityDate")),
)
check("a never-used account has no LastActivityDate", users["newbie"].get("LastActivityDate") is None)
policies = {n: u["Policy"] for n, u in users.items()}

hook = Hook()
env = {
    "LOMBO_IDLE_JELLYFIN_URL": BASE,
    "LOMBO_IDLE_JELLYFIN_API_KEY": key,
    "LOMBO_IDLE_WEBHOOK_URL": hook.url,
    "LOMBO_IDLE_STATE_FILE": str(STATE),
    "LOMBO_IDLE_IGNORE_USERS": "kiosk",
}
live = {**env, "LOMBO_IDLE_DRY_RUN": "false"}

rc, out = app(env, "doctor")
check("doctor passes", rc == 0 and "[FAIL]" not in out, out)

# --- report ------------------------------------------------------------------------------------------------
before = STATE.read_text()
rc, out = app(env, "plan")
listed = [line.split()[1] for line in out.splitlines() if line.startswith("report")]
check("plan lists the idle accounts longest first", listed == ["sam", "alex", "kim", "oldtimer"], out)
check("plan says why others are missing", "Skipped: 2 admin, 1 ignored." in out, out)
check("plan writes nothing", STATE.read_text() == before)
rc, out = app(live, "run")
check(
    "report run alerts once with the list",
    rc == 0 and len(hook.messages) == 1 and "sam: 200 days" in hook.messages[0],
    f"{rc} {hook.messages} {out}",
)
app(live, "run")
check("the same accounts are not reported twice", len(hook.messages) == 1, str(hook.messages))
now_users = {u["Name"]: u for u in call("GET", "/Users", token=tok)}
check("report mode changed no policy", all(now_users[n]["Policy"] == p for n, p in policies.items()))

# --- warn, then disable after WARN_DAYS, with the cap -------------------------------------------------------
dis = {**live, "LOMBO_IDLE_MODE": "disable", "LOMBO_IDLE_WARN_DAYS": "7"}
rc, out = app(dis, "run")
check(
    "disable mode warns first and disables nothing",
    rc == 0 and "disabled:" not in out and sum(line.startswith("warn") for line in out.splitlines()) == 5,
    out,
)
check(
    "the warning alert names the days left",
    "lee (55 days idle) will be disabled in 7 days" in hook.messages[-1]
    and "sam (200 days idle) will be disabled in 7 days" in hook.messages[-1],
    hook.messages[-1],
)
st = json.loads(STATE.read_text())
st["warned"] = {k: v - 8 * DAY for k, v in st["warned"].items()}  # as if the warnings went out 8 days ago
STATE.write_text(json.dumps(st))
rc, out = app(dis, "run")
done = sorted(line.split()[1] for line in out.splitlines() if line.startswith("disabled:"))
check("three are disabled, longest idle first (the cap)", done == ["alex", "kim", "sam"], out)
check("the fourth waits for the next run", "hold     oldtimer" in out and "over the cap of 3" in out, out)
check("lee is not disabled before reaching 60 days", "wait     lee" in out and "in 5 days" in out, out)
after = {u["Name"]: u["Policy"] for u in call("GET", "/Users", token=tok)}
check(
    "only IsDisabled changed on the disabled accounts",
    all(after[n] == {**policies[n], "IsDisabled": True} for n in ["sam", "alex", "kim"]),
    json.dumps({n: [k for k in after[n] if after[n][k] != policies[n].get(k)] for n in ["sam", "alex", "kim"]}),
)
check(
    "the idle administrator and the ignored account are untouched",
    after["boss2"] == policies["boss2"] and after["admin"] == policies["admin"] and after["kiosk"] == policies["kiosk"],
)
try:
    login("sam", "pw")
    check("a disabled account cannot sign in", False, "sign-in worked")
except urllib.error.HTTPError as e:
    check("a disabled account cannot sign in", e.code in (401, 403), str(e.code))

# --- snooze ---------------------------------------------------------------------------------------------------
rc, out = app(env, "snooze", "OldTimer", "--days", "10")
check("snooze by name", rc == 0 and out.startswith("Snoozed oldtimer until"), out)
rc, out = app(env, "plan")
check("a snoozed account is left alone", "oldtimer" not in out and "1 snoozed" in out, out)
rc, out = app(env, "unsnooze", "oldtimer")
check("unsnooze", rc == 0 and "no longer snoozed" in out, out)
check("newbie (no date, first seen by run today) is never flagged", "newbie" not in app(env, "plan")[1])

# --- the guard: more than half of the enabled non-admin accounts idle ---------------------------------------------
for i in range(6):
    ids[f"g{i}"] = call("POST", "/Users/New", {"Name": f"g{i}", "Password": "pw"}, tok)["Id"]
st = json.loads(STATE.read_text())
old = (datetime.now(UTC) - timedelta(days=100)).date().isoformat()
st["first_seen"].update({ids[f"g{i}"]: old for i in range(6)})
STATE.write_text(json.dumps(st))
rc, out = app({**live, "LOMBO_IDLE_MODE": "disable"}, "run")
check(
    "the guard refuses when more than half look idle",
    "[HOLD] 7 of 13 accounts look idle" in out and "disabled:" not in out,
    out,
)
check("the guard is alerted", hook.messages[-1].startswith("Refused: 7 of 13"), hook.messages[-1])
final = {u["Name"]: u["Policy"]["IsDisabled"] for u in call("GET", "/Users", token=tok)}
check("nothing else was disabled", sorted(n for n, d in final.items() if d) == ["alex", "kim", "sam"], str(final))

print("--- webhook messages:")
print("\n---\n".join(hook.messages))
sys.exit(1 if failures else 0)
