"""Command line. Talks to the outside world; core.py decides.

lombo-idle doctor                 check the settings, Jellyfin and the state file; exit 1 on any failure
lombo-idle plan                   show idle accounts and what would happen; changes nothing, ever
lombo-idle run [--loop]           do it (alerts and disables only when DRY_RUN=false); --loop repeats daily
lombo-idle snooze NAME [--days N] leave an account alone for N days (default 30)
lombo-idle unsnooze NAME          end a snooze
"""

import argparse
import os
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from . import __version__, core, notify, state
from .config import Config, ConfigError, from_env
from .jellyfin import Jellyfin, JellyfinError


def _jf(cfg: Config) -> Jellyfin:
    return Jellyfin(cfg.jellyfin_url, cfg.jellyfin_api_key)


def _today(now: float) -> date:
    return datetime.fromtimestamp(now, UTC).date()  # Jellyfin's dates are UTC


@dataclass(frozen=True)
class Round:
    users: list[dict[str, Any]]
    plan: core.Plan
    near_ids: set[str]
    idle_ids: set[str]
    skipped: core.Skipped
    unseen: int  # accounts with no activity date that `run` has not seen yet: not counted until it has


def assess(cfg: Config, users: list[dict[str, Any]], st: dict[str, Any], now: float) -> Round:
    r, today, snoozed = cfg.rules, _today(now), st["snoozed"]
    idle = core.find(users, st["first_seen"], snoozed, set(cfg.ignore), today, now, r.days)
    near = idle
    if r.mode == "disable" and r.warn_days:
        near = core.find(users, st["first_seen"], snoozed, set(cfg.ignore), today, now, r.days - r.warn_days)
    plan = core.decide(idle, near, users, r, st["warned"], now)
    unseen = sum(
        1
        for u in users
        if u["Id"] not in st["first_seen"]
        and not core.day(u.get("LastActivityDate"))
        and not core.day(u.get("LastLoginDate"))
    )
    return Round(
        users,
        plan,
        {x.id for x in near},
        {x.id for x in idle},
        core.skipped(users, snoozed, set(cfg.ignore), now),
        unseen,
    )


def header(cfg: Config) -> str:
    r = cfg.rules
    head = f"Mode: {r.mode} ({'dry run' if cfg.dry_run else 'live'}). Idle after {r.days} days, "
    if r.mode != "disable":
        return head + "nothing is disabled in report mode."
    warn = f"warning {r.warn_days} days before, " if r.warn_days else "no warning first, "
    return head + warn + f"at most {r.max_disable} disables per run."


def show(cfg: Config, rnd: Round) -> None:
    print(header(cfg))
    print("\n".join(str(a) for a in rnd.plan.actions) or "No idle accounts.")
    print(rnd.skipped)
    if rnd.unseen:
        print(f"{rnd.unseen} account(s) have no activity date yet; `run` counts them from the day it sees them.")
    if rnd.plan.guard:
        print(f"[HOLD] {rnd.plan.guard}")


def doctor(cfg: Config) -> int:
    jf = _jf(cfg)
    ok = True

    def reachable() -> str:
        info = jf.public_info()
        return f"{info.get('ServerName')} {info.get('Version')}"

    def key_accepted() -> str:
        jf.info()
        return "yes"

    def accounts() -> str:
        users = jf.users()
        admins = sum(1 for u in users if (u.get("Policy") or {}).get("IsAdministrator"))
        dateless = sum(1 for u in users if not core.day(u.get("LastActivityDate")))
        return f"{len(users)} ({admins} admin, {dateless} with no activity date yet)"

    def state_writable() -> str:
        folder = os.path.dirname(os.path.abspath(cfg.state_file))
        try:
            os.makedirs(folder, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=folder):
                pass
        except OSError as e:
            raise state.StateError(f"{folder}: {e}. Mount a writable folder at /data.") from e
        return cfg.state_file

    checks: list[tuple[str, Callable[[], str]]] = [
        ("Jellyfin reachable", reachable),
        ("API key accepted", key_accepted),
        ("accounts readable", accounts),
        ("state file writable", state_writable),
    ]
    for label, check in checks:
        try:
            print(f"[ ok ] {label}: {check()}")
        except (JellyfinError, state.StateError) as e:
            print(f"[FAIL] {label}: {e}")
            ok = False
    print(f"[ ok ] webhook: {'set' if cfg.webhook_url else 'not set (alerts are skipped)'}")
    print(f"[ ok ] {header(cfg)}")
    return 0 if ok else 1


def plan(cfg: Config, now: float) -> int:
    show(cfg, assess(cfg, _jf(cfg).users(), state.load(cfg.state_file), now))
    return 0


def disable(jf: Jellyfin, user_id: str) -> str:
    """Re-read the account and set Policy.IsDisabled, nothing else. Returns what happened."""
    policy = dict(jf.user(user_id).get("Policy") or {})
    if not policy:
        return "skipped (no policy in Jellyfin's answer)"
    if policy.get("IsAdministrator"):
        return "skipped (administrator)"
    if policy.get("IsDisabled"):
        return "skipped (already disabled)"
    policy["IsDisabled"] = True
    jf.set_policy(user_id, policy)
    return "disabled"


def run_once(cfg: Config, now: float) -> int:
    jf = _jf(cfg)
    with state.locked(cfg.state_file):
        st = state.load(cfg.state_file)
        users = jf.users()
        ids = {u["Id"] for u in users}
        seen = {k: v for k, v in st["first_seen"].items() if k in ids}
        today = _today(now).isoformat()
        st["first_seen"] = {**dict.fromkeys(ids, today), **seen}  # recorded in dry run too: it only notes what exists
        st["snoozed"] = {k: v for k, v in st["snoozed"].items() if v > now}
        rnd = assess(cfg, users, st, now)
        show(cfg, rnd)
        st["warned"], st["alerted"] = core.forget(st["warned"], st["alerted"], rnd.near_ids, rnd.idle_ids)
        if cfg.dry_run:
            state.save(cfg.state_file, st)
            return 0

        failed: list[str] = []
        errors = 0
        actions = []
        for a in rnd.plan.actions:
            if a.kind == "disable":
                try:
                    result = disable(jf, a.id)
                except JellyfinError as e:
                    result, errors = f"[FAIL] {e}", errors + 1
                print(f"{result}: {a.name}" if result == "disabled" else f"{a.name}: {result}")
                if result != "disabled":
                    failed.append(f"Could not disable {a.name}: {result}")
                    continue
            actions.append(a)
        done = core.Plan(actions, rnd.plan.guard)
        text = "\n".join(x for x in (core.message(done, st["alerted"]), *failed) if x)
        try:
            if text and cfg.webhook_url:
                notify.send(cfg.webhook_url, text)
            for a in done.of("warn"):
                st["warned"][a.id] = now
            for a in done.of("report"):
                st["alerted"].setdefault(a.id, now)
        finally:
            state.save(cfg.state_file, st)
    return 1 if errors else 0


def snooze(cfg: Config, name: str, days: int | None, now: float) -> int:
    match = [u for u in _jf(cfg).users() if (u.get("Name") or "").lower() == name.strip().lower()]
    if not match:
        print(f"[FAIL] no account named {name}", file=sys.stderr)
        return 1
    uid, shown = match[0]["Id"], match[0].get("Name")
    with state.locked(cfg.state_file):
        st = state.load(cfg.state_file)
        if days is None:
            had = st["snoozed"].pop(uid, None)
            state.save(cfg.state_file, st)
            print(f"{shown} is no longer snoozed." if had else f"{shown} was not snoozed.")
            return 0
        st["snoozed"][uid] = now + days * core.DAY
        state.save(cfg.state_file, st)
    print(f"Snoozed {shown} until {_today(now + days * core.DAY).isoformat()}.")
    return 0


def _days(value: str) -> int:
    n = int(value)
    if not 1 <= n <= 3650:
        raise argparse.ArgumentTypeError("must be from 1 to 3650")
    return n


def main(argv: list[str] | None = None, env: dict[str, str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lombo-idle", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    sub.add_parser("plan")
    run = sub.add_parser("run")
    run.add_argument("--loop", action="store_true")
    sn = sub.add_parser("snooze")
    sn.add_argument("name")
    sn.add_argument("--days", type=_days, default=30)
    sub.add_parser("unsnooze").add_argument("name")
    args = p.parse_args(argv)

    try:
        cfg = from_env(dict(os.environ) if env is None else env)
    except ConfigError as e:
        print(f"[FAIL] settings: {e}", file=sys.stderr)
        return 2

    try:
        if args.cmd == "doctor":
            return doctor(cfg)
        if args.cmd == "plan":
            return plan(cfg, time.time())
        if args.cmd in {"snooze", "unsnooze"}:
            return snooze(cfg, args.name, getattr(args, "days", None), time.time())
        while True:
            rc = 0
            try:
                rc = run_once(cfg, time.time())
            except (JellyfinError, notify.NotifyError, state.StateError) as e:
                print(f"[FAIL] {e}", file=sys.stderr)  # a loop survives one bad round
                rc = 1
            if not args.loop:
                return rc
            time.sleep(cfg.interval_seconds)
    except (JellyfinError, state.StateError) as e:
        print(f"[FAIL] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
