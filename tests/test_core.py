"""Who is idle, who never is, and what one round does. Pure: plain data in and out."""

from datetime import date

from conftest import account
from lombo_idle import core
from lombo_idle.core import DAY, Rules

TODAY = date(2026, 11, 14)
NOW = 1_794_700_000.0  # 2026-11-14 (UTC), give or take a few hours


def find(users, first_seen=None, snoozed=None, ignore=None, days=60):
    return core.find(users, first_seen or {}, snoozed or {}, ignore or set(), TODAY, NOW, days)


def test_flags_only_people_idle_for_60_days_longest_first():
    users = [
        account("a", "Old", active="2026-09-01T08:00:00Z"),
        account("b", "Recent", active="2026-10-20T08:00:00Z"),
        account("c", "Older", active="2026-06-01T23:59:59.9999999Z"),
    ]
    assert [(r.name, r.days) for r in find(users)] == [("Older", 166), ("Old", 74)]


def test_the_boundary_is_60_whole_days():
    assert find([account("x", active="2026-09-15")])[0].days == 60  # flagged at 60
    assert find([account("x", active="2026-09-16")]) == []  # 59: not


def test_never_listed_admins_disabled_ignored_or_snoozed():
    users = [account("a", admin=True), account("b", disabled=True), account("c"), account("d"), account("e", "Kiosk")]
    out = find(users, snoozed={"c": NOW + 10}, ignore={"kiosk"})
    assert [r.id for r in out] == ["d"]
    assert [r.id for r in find(users, snoozed={"c": NOW - 10})] == ["c", "d", "e"]  # an expired snooze counts
    assert (
        str(core.skipped(users, {"c": NOW + 10}, {"kiosk"}, NOW))
        == "Skipped: 1 admin, 1 disabled, 1 ignored, 1 snoozed."
    )
    assert str(core.skipped([], {}, set(), NOW)) == "Skipped: none."


def test_never_active_is_measured_from_first_seen_and_unknown_is_never_flagged():
    users = [account("new", active=None), account("old", active=None), account("unknown", active=None)]
    out = find(users, first_seen={"new": "2026-11-01", "old": "2026-08-01"})
    assert [(r.id, r.never_active, r.since) for r in out] == [("old", True, "2026-08-01")]
    assert "never active, first seen 2026-08-01" in str(core.Action("report", "old", "old", 105, "2026-08-01", True))


def test_activity_wins_over_first_seen_and_the_later_of_activity_and_login_counts():
    u = account("a", active="2026-06-01T00:00:00Z", login="2026-11-01T00:00:00Z")
    assert find([u], first_seen={"a": "2025-01-01"}) == []
    assert find([account("b", active="2026-06-01")], first_seen={"b": "2026-11-01"})[0].days == 166


def test_a_placeholder_or_broken_date_is_missing_not_ancient():
    assert find([account("a", active="0001-01-01T00:00:00.0000000Z")]) == []
    assert find([account("a", active="garbage")]) == []
    assert core.day(None) is None


def idle(*specs):
    return [core.Idle(i, i, d, "2026-01-01", False) for i, d in specs]


def pool(n):
    return [account(f"p{i}") for i in range(n)]


def test_report_mode_only_reports():
    p = core.decide(idle(("a", 90)), idle(("a", 90)), pool(10), Rules("report"), {}, NOW)
    assert [a.kind for a in p.actions] == ["report"]
    assert p.guard == ""


def test_disable_mode_respects_the_cap_longest_first():
    rows = idle(("a", 99), ("b", 90), ("c", 80), ("d", 70))
    p = core.decide(rows, rows, pool(10), Rules("disable", max_disable=3), {}, NOW)
    assert [(a.id, a.kind) for a in p.actions] == [("a", "disable"), ("b", "disable"), ("c", "disable"), ("d", "hold")]
    assert "cap of 3" in p.of("hold")[0].note


def test_the_guard_refuses_when_more_than_half_look_idle():
    rows = idle(("a", 99), ("b", 90), ("c", 80))
    p = core.decide(rows, rows, pool(5), Rules("disable"), {}, NOW)
    assert {a.kind for a in p.actions} == {"hold"}
    assert "3 of 5" in p.guard
    assert [a.kind for a in core.decide(rows, rows, pool(6), Rules("disable"), {}, NOW).actions] == ["disable"] * 3


def test_admins_and_disabled_accounts_are_not_in_the_pool():
    users = [*pool(2), account("x", admin=True), account("y", disabled=True), account("z", admin=True)]
    assert core.pool_size(users) == 2
    rows = idle(("a", 99), ("b", 90))
    assert core.decide(rows, rows, users[:1] + users[2:], Rules("disable"), {}, NOW).guard


def test_warn_first_then_wait_then_disable():
    rules = Rules("disable", days=60, warn_days=7)
    near = idle(("long", 200), ("soon", 55))
    rows = near[:1]
    first = core.decide(rows, near, pool(10), rules, {}, NOW)
    # long idle on the first run: warned, never disabled on the spot
    assert [(a.id, a.kind, a.note) for a in first.actions] == [
        ("long", "warn", "will be disabled in 7 days"),
        ("soon", "warn", "will be disabled in 7 days"),
    ]
    three = core.decide(rows, near, pool(10), rules, {"long": NOW - 3 * DAY, "soon": NOW - 3 * DAY}, NOW)
    assert [(a.kind, a.note) for a in three.actions] == [
        ("wait", "will be disabled in 4 days"),
        ("wait", "will be disabled in 5 days"),  # never before it reaches the limit itself
    ]
    later = core.decide(
        rows, idle(("long", 207), ("soon", 59)), pool(10), rules, {"long": NOW - 7 * DAY, "soon": NOW - 6 * DAY}, NOW
    )
    assert [(a.id, a.kind, a.note) for a in later.actions] == [
        ("long", "disable", ""),
        ("soon", "wait", "will be disabled in 1 day"),
    ]


def test_a_warning_counts_the_days_still_left_to_the_limit():
    p = core.decide([], idle(("x", 50)), pool(10), Rules("disable", days=60, warn_days=7), {}, NOW)
    assert p.actions[0].note == "will be disabled in 10 days"


def test_the_guard_also_holds_warnings():
    rows = idle(("a", 99), ("b", 90))
    p = core.decide(rows, rows, pool(3), Rules("disable", warn_days=7), {}, NOW)
    assert [a.kind for a in p.actions] == ["hold", "hold"]


def test_forget_drops_what_no_longer_applies():
    warned, alerted = core.forget({"a": 1.0, "b": 2.0}, {"a": 1.0, "c": 3.0}, {"a"}, {"c"})
    assert warned == {"a": 1.0}
    assert alerted == {"c": 3.0}


def test_message_has_only_what_is_new():
    rows = idle(("a", 99), ("b", 90))
    p = core.decide(rows, rows, pool(10), Rules("report"), {}, NOW)
    assert core.message(p, {"a": NOW}) == "Idle Jellyfin accounts:\n- b: 90 days"
    assert core.message(p, {"a": NOW, "b": NOW}) == ""
    d = core.decide(rows, rows, pool(10), Rules("disable", max_disable=1), {}, NOW)
    assert core.message(d, {}) == "Disabled idle Jellyfin accounts:\n- a (99 days idle)"
    g = core.decide(rows, rows, pool(2), Rules("disable"), {}, NOW)
    assert core.message(g, {}).startswith("Refused: 2 of 2 accounts look idle")
    w = core.decide([], idle(("x", 50)), pool(10), Rules("disable", warn_days=7), {}, NOW)
    assert core.message(w, {}).endswith(":\n- x (50 days idle) will be disabled in 10 days")
