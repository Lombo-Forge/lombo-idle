import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from conftest import account
from lombo_idle import cli, notify, state
from lombo_idle.cli import main
from lombo_idle.config import SETTINGS, ConfigError, from_env
from lombo_idle.jellyfin import Jellyfin, JellyfinError

ROOT = Path(__file__).resolve().parent.parent


def ago(days):
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.0000000Z")


def people(fake, *specs):
    fake.users += [account(name, name.capitalize(), active=ago(d) if d is not None else None) for name, d in specs]


def live(env, **extra):
    return {**env, "LOMBO_IDLE_DRY_RUN": "false", **{f"LOMBO_IDLE_{k}": v for k, v in extra.items()}}


def test_config_defaults_are_safe(env):
    cfg = from_env(env)
    assert cfg.dry_run is True
    assert cfg.rules.mode == "report"
    assert (cfg.rules.days, cfg.rules.warn_days, cfg.rules.max_disable) == (60, 0, 3)
    assert cfg.interval_seconds == 86400
    assert from_env({**env, "LOMBO_IDLE_IGNORE_USERS": " Kiosk, guest ,,"}).ignore == {"kiosk", "guest"}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LOMBO_IDLE_JELLYFIN_URL", "jellyfin:8096"),
        ("LOMBO_IDLE_JELLYFIN_API_KEY", "changeme"),
        ("LOMBO_IDLE_WEBHOOK_URL", "ftp://x"),
        ("LOMBO_IDLE_INTERVAL_SECONDS", "5"),
        ("LOMBO_IDLE_INTERVAL_SECONDS", "soon"),
        ("LOMBO_IDLE_MODE", "delete"),
        ("LOMBO_IDLE_INACTIVE_DAYS", "3"),
        ("LOMBO_IDLE_WARN_DAYS", "60"),
        ("LOMBO_IDLE_WARN_DAYS", "-1"),
        ("LOMBO_IDLE_MAX_DISABLE_PER_RUN", "0"),
        ("LOMBO_IDLE_DRY_RUN", "treu"),
    ],
)
def test_config_rejects_bad_values_and_names_the_setting(env, name, value):
    with pytest.raises(ConfigError, match=name):
        from_env({**env, name: value})


def test_every_setting_is_in_env_example():
    text = (ROOT / ".env.example").read_text()
    assert set(re.findall(r"^#?\s*LOMBO_IDLE_(\w+)=", text, re.M)) == set(SETTINGS)


def test_client_sends_the_key_and_reports_failures(fake):
    assert Jellyfin(fake.url, "good-key").users()[0]["Name"] == "Admin"
    assert fake.requests[-1]["auth"] == 'MediaBrowser Token="good-key"'
    with pytest.raises(JellyfinError, match="HTTP 401"):
        Jellyfin(fake.url, "wrong").info()
    with pytest.raises(JellyfinError):
        Jellyfin("http://127.0.0.1:1", "k", timeout=1).public_info()
    with pytest.raises(JellyfinError, match="HTTP 404"):
        Jellyfin(fake.url, "good-key").user("nobody")


def test_notify_posts_json(fake):
    notify.send(fake.url + "/hook", "hello")
    assert fake.posts()[0]["body"] == {"content": "hello", "text": "hello"}
    with pytest.raises(notify.NotifyError):
        notify.send("http://127.0.0.1:1/hook", "x", timeout=1)


def test_doctor_passes_and_fails(env, fake, capsys, tmp_path):
    people(fake, ("sam", None))
    assert main(["doctor"], env) == 0
    out = capsys.readouterr().out
    assert "[FAIL]" not in out
    assert "accounts readable: 2 (1 admin, 1 with no activity date yet)" in out
    assert main(["doctor"], {**env, "LOMBO_IDLE_JELLYFIN_API_KEY": "wrong"}) == 1
    assert "API key accepted: /System/Info: HTTP 401" in capsys.readouterr().out
    (tmp_path / "file").write_text("")
    assert main(["doctor"], {**env, "LOMBO_IDLE_STATE_FILE": str(tmp_path / "file" / "s.json")}) == 1
    assert "[FAIL] state file writable" in capsys.readouterr().out


def test_bad_settings_exit_2(capsys):
    assert main(["plan"], {}) == 2
    assert "LOMBO_IDLE_JELLYFIN_URL" in capsys.readouterr().err


def test_plan_never_writes_posts_or_disables(env, fake, capsys):
    people(fake, ("sam", 90), ("alex", 10), ("new", None))
    assert main(["plan"], live(env, MODE="disable")) == 0
    out = capsys.readouterr().out
    assert "Mode: disable (live). Idle after 60 days, no warning first, at most 3 disables per run." in out
    assert "disable  Sam  90 days idle" in out
    assert "1 account(s) have no activity date yet" in out
    assert fake.posts() == []
    assert not Path(env["LOMBO_IDLE_STATE_FILE"]).exists()


def test_dry_run_records_first_seen_only(env, fake, capsys):
    people(fake, ("sam", 90), ("new", None))
    assert main(["run"], {**env, "LOMBO_IDLE_MODE": "disable"}) == 0
    assert fake.posts() == []
    st = state.load(env["LOMBO_IDLE_STATE_FILE"])
    assert set(st["first_seen"]) == {"u-admin", "sam", "new"}
    assert st["warned"] == st["alerted"] == {}


def test_report_mode_alerts_once_and_never_disables(env, fake):
    people(fake, ("sam", 90), ("alex", 10))
    assert main(["run"], live(env)) == 0
    assert fake.hooks() == ["Idle Jellyfin accounts:\n- Sam: 90 days"]
    assert main(["run"], live(env)) == 0
    assert len(fake.hooks()) == 1  # the same account is not reported every day
    assert fake.posts("/Users") == []


def test_disable_sets_only_is_disabled_and_never_touches_an_admin(env, fake, capsys):
    fake.users[0]["LastActivityDate"] = ago(400)
    people(fake, ("sam", 90), ("alex", 10), ("kim", 5))
    before = json.loads(json.dumps(fake.users[1]["Policy"]))
    assert main(["run"], live(env, MODE="disable")) == 0
    posts = fake.posts("/Users")
    assert [p["path"] for p in posts] == ["/Users/sam/Policy"]
    assert posts[0]["body"] == {**before, "IsDisabled": True}
    assert fake.users[0]["Policy"]["IsDisabled"] is False
    assert "disabled: Sam" in capsys.readouterr().out
    assert fake.hooks() == ["Disabled idle Jellyfin accounts:\n- Sam (90 days idle)"]
    assert main(["run"], live(env, MODE="disable")) == 0  # now disabled: skipped, nothing more happens
    assert len(fake.posts("/Users")) == 1


def test_the_cap_and_the_guard(env, fake, capsys):
    people(fake, *[(f"old{i}", 90 + i) for i in range(4)], *[(f"fresh{i}", 1) for i in range(5)])
    assert main(["run"], live(env, MODE="disable", MAX_DISABLE_PER_RUN="2")) == 0
    assert [p["path"] for p in fake.posts("/Users")] == ["/Users/old3/Policy", "/Users/old2/Policy"]
    assert "over the cap of 2 per run" in capsys.readouterr().out
    people(fake, *[(f"gone{i}", 200) for i in range(6)])
    assert main(["run"], live(env, MODE="disable")) == 0
    out = capsys.readouterr().out
    assert "[HOLD] 8 of 13 accounts look idle" in out
    assert len(fake.posts("/Users")) == 2
    assert fake.hooks()[-1].startswith("Refused: 8 of 13")


def test_warn_then_disable_after_warn_days(env, fake, monkeypatch):
    people(fake, ("sam", 90), *[(f"fresh{i}", 1) for i in range(3)])
    e = live(env, MODE="disable", WARN_DAYS="7")
    assert main(["run"], e) == 0
    assert fake.hooks()[0].endswith("\n- Sam (90 days idle) will be disabled in 7 days")
    assert len(fake.hooks()) == 1
    assert fake.posts("/Users") == []
    real = cli.time.time
    monkeypatch.setattr(cli.time, "time", lambda: real() + 3 * 86400)
    assert main(["run"], e) == 0
    assert fake.posts("/Users") == []
    assert len(fake.hooks()) == 1  # waiting is quiet
    monkeypatch.setattr(cli.time, "time", lambda: real() + 7 * 86400 + 60)
    assert main(["run"], e) == 0
    assert [p["path"] for p in fake.posts("/Users")] == ["/Users/sam/Policy"]


def test_a_failed_disable_is_reported_and_exits_1(env, fake, capsys):
    people(fake, ("sam", 90), *[(f"fresh{i}", 1) for i in range(3)])
    fake.fail_policy = True
    assert main(["run"], live(env, MODE="disable")) == 1
    assert "Could not disable Sam: [FAIL] /Users/sam/Policy: HTTP 500" in fake.hooks()[0]


def test_an_account_made_admin_since_the_list_is_skipped(fake):
    people(fake, ("sam", 90))
    fake.users[1]["Policy"]["IsAdministrator"] = True
    assert cli.disable(Jellyfin(fake.url, "good-key"), "sam") == "skipped (administrator)"
    fake.users[1]["Policy"] = {"IsDisabled": True}
    assert cli.disable(Jellyfin(fake.url, "good-key"), "sam") == "skipped (already disabled)"
    fake.users[1]["Policy"] = {}
    assert cli.disable(Jellyfin(fake.url, "good-key"), "sam").startswith("skipped (no policy")
    assert fake.posts() == []


def test_snooze_and_unsnooze(env, fake, capsys):
    people(fake, ("sam", 90), *[(f"fresh{i}", 1) for i in range(3)])
    assert main(["snooze", "SAM", "--days", "10"], env) == 0
    assert "Snoozed Sam until" in capsys.readouterr().out
    assert main(["plan"], env) == 0
    out = capsys.readouterr().out
    assert "No idle accounts." in out
    assert "1 snoozed" in out
    assert main(["unsnooze", "sam"], env) == 0
    assert "Sam is no longer snoozed." in capsys.readouterr().out
    assert main(["unsnooze", "sam"], env) == 0
    assert "Sam was not snoozed." in capsys.readouterr().out
    assert main(["snooze", "nobody"], env) == 1
    with pytest.raises(SystemExit):
        main(["snooze", "sam", "--days", "0"], env)


def test_a_round_survives_errors(env, fake, capsys):
    assert main(["run"], {**env, "LOMBO_IDLE_JELLYFIN_API_KEY": "wrong"}) == 1
    assert "HTTP 401" in capsys.readouterr().err
    assert main(["plan"], {**env, "LOMBO_IDLE_JELLYFIN_API_KEY": "wrong"}) == 1


def test_a_broken_webhook_keeps_the_state(env, fake):
    people(fake, ("sam", 90))
    e = live(env, WEBHOOK_URL="http://127.0.0.1:1/hook")
    assert main(["run"], e) == 1
    st = state.load(env["LOMBO_IDLE_STATE_FILE"])
    assert "sam" in st["first_seen"]
    assert st["alerted"] == {}  # not alerted, so the next round tries again


def test_state_survives_damage(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("not json")
    assert state.load(str(p)) == state.empty()
    p.write_text('{"first_seen": [], "snoozed": {"a": 1}}')
    assert state.load(str(p)) == {**state.empty(), "snoozed": {"a": 1}}
    (tmp_path / "f").write_text("")
    with pytest.raises(state.StateError):
        state.save(str(tmp_path / "f" / "s.json"), {})
