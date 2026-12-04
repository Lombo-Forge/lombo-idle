# How it is built

## Contents

- [The shape](#the-shape)
- [core.py: what it takes and returns](#corepy-what-it-takes-and-returns)
- [The state file](#the-state-file)
- [Settings](#settings)
- [What each command prints](#what-each-command-prints)
- [Safe by default](#safe-by-default)
- [Adding a Jellyfin call](#adding-a-jellyfin-call)

## The shape

```
Jellyfin  <--  jellyfin.py  -->  cli.py  -->  core.py (decides)
                                   |  \
                                   |   +-->  state.py   -->  state.json (first seen, snoozes, warnings, alerts)
                                   +------>  notify.py  -->  your webhook
```

`cli.py` reads `/Users` and the state file, hands plain data to `core.py`, prints the answer and, when
`DRY_RUN=false`, acts on it: alerts and (in `MODE=disable`) disables accounts. `core.py` never touches the
network, the disk or the clock: today's date and the time are passed in.

## core.py: what it takes and returns

`find(users, first_seen, snoozed, ignore, today, now, days) -> list[Idle]`

- `users`: the rows of Jellyfin's `GET /Users` (`Id`, `Name`, `Policy`, `LastActivityDate`, `LastLoginDate`).
- `first_seen`: user id to `YYYY-MM-DD`, from the state file. `snoozed`: user id to an epoch time (snoozed until).
- `ignore`: lower-case names from `IGNORE_USERS`.
- Returns the accounts idle for `days` or more, longest first. Each `Idle` has `id`, `name`, `days` (whole days
  idle), `since` (`YYYY-MM-DD`: the last activity, or the first-seen day) and `never_active`.
- Never returned: administrators, accounts already disabled, ignored names, accounts snoozed until after `now`.
- The reference day is the later of `LastActivityDate` and `LastLoginDate`. With neither, it is `first_seen`.
  With none of the three the account is **not flagged** (never guess towards disabling). A date before the
  year 2000 counts as missing.

`skipped(users, snoozed, ignore, now) -> Skipped` counts the accounts `find` never lists (admin, disabled, ignored,
snoozed), so `plan` can say why someone is missing.

`message(plan, alerted) -> str` is the alert text for one round (empty when there is nothing new).

`decide(idle, near, users, rules, warned, now) -> Plan`

- `idle`: `find(...)` with `days = INACTIVE_DAYS`. `near`: `find(...)` with `days = INACTIVE_DAYS - WARN_DAYS`
  (the same list when warnings are off).
- `rules`: `Rules(mode, days, warn_days, max_disable)`. `warned`: user id to the epoch time of the warning.
- Returns a `Plan`: a list of `Action(kind, id, name, days, since, never_active, note)` and a `guard` text
  (empty, or why nothing will be disabled). Kinds:
  - `report`: idle, `MODE=report`.
  - `warn`: `MODE=disable`, `WARN_DAYS` set, not warned yet. `note` says "will be disabled in N days".
  - `wait`: warned already, the waiting time is not over. `note` says how many days are left.
  - `disable`: idle, warned long enough (or warnings off), within the cap.
  - `hold`: would be disabled, but the cap (`MAX_DISABLE_PER_RUN`) is reached or the guard tripped.
- **The guard:** when more than half of the non-admin, enabled accounts are idle, every `warn` and `disable`
  becomes `hold` and `guard` says why. That many idle accounts at once usually means the data is wrong (a restored
  database, a Jellyfin update that reset dates), not that half the people left.
- A disable needs `now - warned >= WARN_DAYS` days, so an account already long idle on the first run is warned
  first, never disabled on the spot.

`forget(warned, alerted, near_ids, idle_ids) -> (warned, alerted)` drops warnings for accounts that are no longer
near the limit and alerts for accounts no longer idle, so a later idle stretch warns and alerts again.

## The state file

`STATE_FILE` (default `/data/state.json`), JSON, written to a temporary name and renamed. A missing or damaged
file means "start fresh". Keys, each a map from the Jellyfin user id:

| Key | Value | Written by |
|---|---|---|
| `first_seen` | `YYYY-MM-DD`, the day `run` first saw the account | `run`, in dry run too (it only records what exists) |
| `snoozed` | epoch time the snooze ends | `snooze`, `unsnooze`; expired ones are dropped by `run` |
| `warned` | epoch time the warning alert was sent | `run`, only when `DRY_RUN=false` |
| `alerted` | epoch time the account was first reported idle | `run`, only when `DRY_RUN=false` |

`run` and `snooze` hold a lock file next to the state file, so they never overwrite each other.

## Settings

Every setting is an environment variable with the `LOMBO_IDLE_` prefix, validated in `config.py`; a bad value stops
the app with a message that names the variable (exit code 2).

| Setting | Default | Rule |
|---|---|---|
| `JELLYFIN_URL` | none | `http://` or `https://` URL |
| `JELLYFIN_API_KEY` | none | not empty, not `changeme` |
| `WEBHOOK_URL` | empty | empty, or an `http(s)` URL |
| `DRY_RUN` | `true` | strict true or false |
| `MODE` | `report` | `report` or `disable` |
| `INACTIVE_DAYS` | `60` | whole number, at least 7 |
| `WARN_DAYS` | `0` (off) | whole number, 0 or more, less than `INACTIVE_DAYS` |
| `MAX_DISABLE_PER_RUN` | `3` | whole number, at least 1 |
| `IGNORE_USERS` | empty | comma-separated names, matched without case |
| `STATE_FILE` | `/data/state.json` | a path |
| `INTERVAL_SECONDS` | `86400` | whole number, at least 60 |

## What each command prints

`doctor`: one `[ ok ]` or `[FAIL]` line per check (Jellyfin reachable, API key accepted, accounts readable with the
admin and no-date counts, state file writable, webhook, mode). Exit 1 on any `[FAIL]`.

`plan`: a header line (mode, dry run or live, the limits), one line per action, then a `Skipped:` line and, when the
guard tripped, a `[HOLD]` line. Never writes the state file, never alerts, never changes Jellyfin.

```text
Mode: disable (dry run). Idle after 60 days, warning 7 days before, at most 3 disables per run.
disable  sam    92 days idle (last active 2026-09-03)
warn     alex   55 days idle (never active, first seen 2026-10-10): will be disabled in 7 days
hold     kim    81 days idle (last active 2026-09-14): over the cap of 3 per run, next run
Skipped: 1 admin, 1 disabled, 1 ignored, 1 snoozed.
```

`run`: the same lines as `plan`, then for each disable `disabled: <name>` (or `[FAIL] <name>: <reason>`), and one
alert per round with the new reports, warnings, disables and the guard. In dry run nothing is sent or changed and the
state only gains `first_seen` dates. `--loop` repeats every `INTERVAL_SECONDS`; one failed round is printed and the
next still runs.

`snooze NAME [--days 30]`: `Snoozed NAME until YYYY-MM-DD.` `unsnooze NAME`: `NAME is no longer snoozed.` (or
`NAME was not snoozed.`). An unknown name exits 1 with `[FAIL] no account named NAME`.

## Safe by default

- `DRY_RUN` is true and `MODE` is `report` until the person changes them.
- `plan` never changes anything and never alerts.
- Disabling re-reads the account first and changes only `Policy.IsDisabled`: it GETs the user, sets that one
  field, and POSTs the whole policy back. An administrator or an already disabled account is never posted.
- The guard and the cap limit what one bad round can do.
- A missing activity date is never read as "idle".

## Adding a Jellyfin call

Add a method to `Jellyfin` in `jellyfin.py`, the path to the fake in `tests/conftest.py`, and a test. Check a new
call against a throwaway Jellyfin before relying on it (`test/real-jellyfin/run.sh`).
