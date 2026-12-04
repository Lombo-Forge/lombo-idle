# How it works

## Contents

- [When an account is idle](#when-an-account-is-idle)
- [What updates the activity date](#what-updates-the-activity-date)
- [Who is never listed](#who-is-never-listed)
- [What one run does](#what-one-run-does)
- [The lines of plan](#the-lines-of-plan)
- [The safety limits](#the-safety-limits)
- [Alerts](#alerts)

## When an account is idle

Once a day LomboIdle reads every account from Jellyfin (`GET /Users`). For each one it takes the later of
`LastActivityDate` and `LastLoginDate`. If that day is `INACTIVE_DAYS` (60) or more whole days ago, the account is idle.
Days are counted in UTC, as Jellyfin stores them.

An account that has **never** been used has neither date. It is then measured from the day LomboIdle first saw it
(`first_seen` in the state file, written by `run`), so a new or just-imported account is never flagged early. With no
date at all (an account `run` has not seen yet) it is **not flagged**: a missing date never counts towards disabling.
A placeholder date before the year 2000 counts as missing.

This means that on a fresh install, accounts that were never used are only flagged `INACTIVE_DAYS` after LomboIdle
first ran. Accounts with a real activity date are judged by it straight away.

## What updates the activity date

Checked on a throwaway Jellyfin 12.4 (2026-12-04):

| What the person does | `LastActivityDate` | `LastLoginDate` |
|---|---|---|
| Signs in (any app) | set to now | set to now |
| An app reports its session (`/Sessions/Capabilities/Full` when it opens, `/Sessions/Playing` during playback) | set to now | unchanged |
| Plain reads with an old sign-in (`/Users/Me`, `/Items`), even a minute later | unchanged | unchanged |
| A new account nobody has used | empty | empty |

Jellyfin apps report their session when they start, so opening an app counts as activity, not only playing
something. Calls made with LomboIdle's own API key do not touch anyone's dates.

## Who is never listed

- Administrators.
- Accounts already disabled.
- Names in `IGNORE_USERS` (matched without case).
- Snoozed accounts (`lombo-idle snooze NAME --days N`), until the snooze ends.

`plan` ends with a `Skipped:` line that counts each kind, so you can see why someone is missing.

## What one run does

1. Reads the accounts and the state file. Records `first_seen` for accounts it has not seen before (also in dry run:
   it only notes what exists). Drops ended snoozes.
2. Works out the plan (below) and prints it.
3. In dry run, stops there.
4. Otherwise, in `MODE=disable`, disables the accounts marked `disable`: it reads the account again, stops if it is now
   an administrator or already disabled, sets `Policy.IsDisabled` to true and sends the whole policy back, so nothing
   else on the account changes. A disabled account can no longer sign in (checked on 12.4).
5. Sends one alert with what is new this round, and records which warnings and reports were sent.

## The lines of plan

| Line | Meaning |
|---|---|
| `report` | Idle, and `MODE=report`: it is only listed and alerted. |
| `warn` | `MODE=disable` with `WARN_DAYS`: the account is within `WARN_DAYS` of the limit and was not warned yet. The alert says "will be disabled in N days". |
| `wait` | Warned already; the days left are shown. No new alert. |
| `disable` | Idle, warned long enough (or warnings are off), within the cap: this run disables it. |
| `hold` | Would be disabled or warned, but the cap or the guard stops it this run. The note says which. |

With warnings on, an account is disabled only when both are true: it is idle, and its warning went out at least
`WARN_DAYS` days ago. So an account that is already very idle the first time you switch on `disable` mode is warned
first, never disabled on the spot. If the person signs in after the warning, the warning is forgotten and a later
idle stretch warns again.

## The safety limits

- **The cap:** at most `MAX_DISABLE_PER_RUN` (3) disables per run, the longest idle first. The rest are `hold` and
  go in the next run (a day later with `--loop`).
- **The guard:** when more than half of the non-admin, enabled accounts are idle in the same run, nothing is
  disabled or warned, and the alert says "Refused". So many idle accounts at once usually means the dates are wrong
  (a database restored from an old backup, a Jellyfin update), not that half the people left. A server with a single
  non-admin account never disables it for the same reason: one of one is more than half.
- **Dry run** (the default) changes nothing and sends nothing.

## Alerts

One message per run, only with what is new: newly idle accounts in `report` mode (each account is reported once
until it becomes active again), warnings, disables, failed disables, and the guard. Nothing new, no message. The
message is JSON with the text under `content` (Discord) and `text` (Slack and compatible). Without a webhook the same
lines are in the log.
