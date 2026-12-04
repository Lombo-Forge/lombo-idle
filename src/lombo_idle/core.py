"""The decisions. Pure: no network, no disk, no clock, so tests need no fakes.

An account is idle when its last activity (the later of Jellyfin's LastActivityDate and LastLoginDate) is
INACTIVE_DAYS or more ago. An account with no activity at all is measured from when this app first saw it
(first_seen in the state file), so a new or just-imported account is never flagged early, and an account with no
date at all is never flagged (never guess towards disabling). Never listed: administrators, accounts already
disabled, ignored names and snoozed accounts. See docs/architecture.md for the contract.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

DAY = 86400
EARLIEST = date(2000, 1, 1)  # older dates are placeholders (0001-01-01), not real activity


@dataclass(frozen=True)
class Idle:
    id: str
    name: str
    days: int
    since: str  # YYYY-MM-DD: the last activity, or the first-seen day when never active
    never_active: bool


@dataclass(frozen=True)
class Rules:
    mode: str = "report"  # "report" or "disable"
    days: int = 60
    warn_days: int = 0  # 0 = no warning before a disable
    max_disable: int = 3


@dataclass(frozen=True)
class Action:
    kind: str  # report, warn, wait, disable, hold
    id: str
    name: str
    days: int
    since: str
    never_active: bool
    note: str = ""

    def __str__(self) -> str:
        since = f"never active, first seen {self.since}" if self.never_active else f"last active {self.since}"
        return f"{self.kind:<8} {self.name}  {self.days} days idle ({since})" + (f": {self.note}" if self.note else "")


@dataclass(frozen=True)
class Plan:
    actions: list[Action] = field(default_factory=list)
    guard: str = ""  # why nothing is disabled this round; empty when the guard did not trip

    def of(self, kind: str) -> list[Action]:
        return [a for a in self.actions if a.kind == kind]


@dataclass(frozen=True)
class Skipped:
    admin: int = 0
    disabled: int = 0
    ignored: int = 0
    snoozed: int = 0

    def __str__(self) -> str:
        parts = [
            f"{n} {label}"
            for n, label in (
                (self.admin, "admin"),
                (self.disabled, "disabled"),
                (self.ignored, "ignored"),
                (self.snoozed, "snoozed"),
            )
            if n
        ]
        return "Skipped: " + (", ".join(parts) if parts else "none") + "."


def day(value: Any) -> date | None:
    """'2026-09-01T12:00:00.1234567Z' or '2026-09-01' -> a date; anything else, or a placeholder, -> None."""
    try:
        d = datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    return d if d >= EARLIEST else None


def _why_skipped(u: dict[str, Any], snoozed: dict[str, float], ignore: set[str], now: float) -> str:
    p = u.get("Policy") or {}
    if p.get("IsAdministrator"):
        return "admin"
    if p.get("IsDisabled"):
        return "disabled"
    if (u.get("Name") or "").strip().lower() in ignore:
        return "ignored"
    if snoozed.get(u["Id"], 0) > now:
        return "snoozed"
    return ""


def skipped(users: list[dict[str, Any]], snoozed: dict[str, float], ignore: set[str], now: float) -> Skipped:
    why = [_why_skipped(u, snoozed, ignore, now) for u in users]
    return Skipped(*(why.count(k) for k in ("admin", "disabled", "ignored", "snoozed")))


def find(
    users: list[dict[str, Any]],
    first_seen: dict[str, str],
    snoozed: dict[str, float],
    ignore: set[str],
    today: date,
    now: float,
    days: int,
) -> list[Idle]:
    """Accounts idle for `days` or more, longest first."""
    out = []
    for u in users:
        if _why_skipped(u, snoozed, ignore, now):
            continue
        seen = [d for d in (day(u.get("LastActivityDate")), day(u.get("LastLoginDate"))) if d]
        active = max(seen) if seen else None
        ref = active or day(first_seen.get(u["Id"]))
        if ref is None:
            continue
        idle = (today - ref).days
        if idle >= days:
            out.append(Idle(u["Id"], u.get("Name") or "", idle, ref.isoformat(), active is None))
    out.sort(key=lambda r: (-r.days, r.name.lower()))
    return out


def pool_size(users: list[dict[str, Any]]) -> int:
    """Non-admin, enabled accounts: the ones that could ever be flagged."""
    return sum(
        1
        for u in users
        if not (u.get("Policy") or {}).get("IsAdministrator") and not (u.get("Policy") or {}).get("IsDisabled")
    )


def _in(n: int) -> str:
    return f"will be disabled in {n} day{'' if n == 1 else 's'}"


def decide(
    idle: list[Idle], near: list[Idle], users: list[dict[str, Any]], rules: Rules, warned: dict[str, float], now: float
) -> Plan:
    """What to do this round. `idle` is find(days), `near` is find(days - warn_days)."""

    def act(kind: str, r: Idle, note: str = "") -> Action:
        return Action(kind, r.id, r.name, r.days, r.since, r.never_active, note)

    if rules.mode != "disable":
        return Plan([act("report", r) for r in idle])

    pool = pool_size(users)
    guard = ""
    if len(idle) * 2 > pool:
        guard = (
            f"{len(idle)} of {pool} accounts look idle, more than half: nothing is disabled. "
            "Check the activity dates in Jellyfin (a restore or an update can reset them)."
        )

    actions: list[Action] = []
    disables = 0
    idle_ids = {r.id for r in idle}
    for r in near:  # near includes every idle account, longest first
        at = warned.get(r.id)
        to_limit = max(rules.days - r.days, 0)  # days until it reaches INACTIVE_DAYS
        if rules.warn_days and at is None:
            left = max(to_limit, rules.warn_days)
            actions.append(act("hold", r, guard) if guard else act("warn", r, _in(left)))
            continue
        waited = int((now - at) // DAY) if at is not None else 0
        left = max(to_limit, rules.warn_days - waited) if rules.warn_days else to_limit
        if r.id not in idle_ids or left > 0:
            actions.append(act("wait", r, _in(left)))
        elif guard:
            actions.append(act("hold", r, guard))
        elif disables >= rules.max_disable:
            actions.append(act("hold", r, f"over the cap of {rules.max_disable} per run, next run"))
        else:
            disables += 1
            actions.append(act("disable", r))
    return Plan(actions, guard)


def forget(
    warned: dict[str, float], alerted: dict[str, float], near_ids: set[str], idle_ids: set[str]
) -> tuple[dict[str, float], dict[str, float]]:
    """Drop warnings for accounts no longer near the limit and alerts for accounts no longer idle, so a later idle
    stretch warns and alerts again."""
    return ({k: v for k, v in warned.items() if k in near_ids}, {k: v for k, v in alerted.items() if k in idle_ids})


def message(plan: Plan, alerted: dict[str, float]) -> str:
    """The alert text for one round: new reports, warnings, disables and the guard. Empty when there is nothing new."""
    lines = []
    new = [a for a in plan.of("report") if a.id not in alerted]
    if new:
        lines.append("Idle Jellyfin accounts:")
        lines += [f"- {a.name}: {a.days} days" for a in new]
    if plan.of("warn"):
        lines.append("Idle Jellyfin accounts, disabled unless they sign in or are snoozed:")
        lines += [f"- {a.name} ({a.days} days idle) {a.note}" for a in plan.of("warn")]
    if plan.of("disable"):
        lines.append("Disabled idle Jellyfin accounts:")
        lines += [f"- {a.name} ({a.days} days idle)" for a in plan.of("disable")]
    if plan.guard and (plan.of("hold") or plan.of("disable")):
        lines.append(f"Refused: {plan.guard}")
    return "\n".join(lines)
