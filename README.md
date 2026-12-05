<p align="center"><img src="assets/banner.svg" alt="LomboIdle" width="100%"></p>

<p align="center">
  <a href="LICENSE"><img alt="License: GPL-3.0" src="https://img.shields.io/github/license/Lombo-Forge/lombo-idle"></a>
  <a href="https://github.com/Lombo-Forge/lombo-idle/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/Lombo-Forge/lombo-idle/ci.yml?branch=main&label=CI"></a>
  <a href="https://github.com/Lombo-Forge/lombo-idle/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://img.shields.io/github/actions/workflow/status/Lombo-Forge/lombo-idle/codeql.yml?branch=main&label=CodeQL"></a>
  <a href="https://github.com/Lombo-Forge/lombo-idle/releases"><img alt="Release" src="https://img.shields.io/github/v/release/Lombo-Forge/lombo-idle?include_prereleases"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue">
  <a href="https://ko-fi.com/datlombardo"><img alt="Support on Ko-fi" src="https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=ko-fi&logoColor=white"></a>
</p>

# LomboIdle

Finds Jellyfin accounts nobody has used for a while (60 days by default), tells you on a webhook, and, if you
switch it on, disables them, a few at a time and never an administrator.

```text
$ lombo-idle plan
Mode: disable (dry run). Idle after 60 days, warning 7 days before, at most 3 disables per run.
disable  sam  200 days idle (last active 2026-05-18)
disable  alex  150 days idle (last active 2026-07-07)
disable  kim  120 days idle (last active 2026-08-06)
hold     oldtimer  100 days idle (never active, first seen 2026-08-26): over the cap of 3 per run, next run
wait     lee  55 days idle (last active 2026-10-10): will be disabled in 5 days
Skipped: 2 admin, 1 ignored.
```

## Contents

- [Install in a minute](#install-in-a-minute)
- [Commands](#commands)
- [Settings](#settings)
- [What stays the same in 0.x](#what-stays-the-same-in-0x)
- [What is not verified](#what-is-not-verified)
- [FAQ](#faq)
- [Go further](#go-further)
- [Contributing and licence](#contributing-and-licence)

## Install in a minute

1. In Jellyfin, open Dashboard > API Keys and create a key for LomboIdle.
2. Copy `.env.example` to `.env` and fill in the URL and key (and a webhook, if you want alerts).
3. Start it:
   ```sh
   mkdir data && sudo chown 999 data
   docker compose -f compose.example.yaml up -d
   docker compose -f compose.example.yaml exec lombo-idle lombo-idle doctor
   ```

It starts in dry-run, report-only mode: it changes nothing and sends nothing. Run `lombo-idle plan` to see who it
would list. Set `LOMBO_IDLE_DRY_RUN=false` to get alerts, and `LOMBO_IDLE_MODE=disable` only when you also want it
to disable accounts. Leave it running for a while first: an account with no activity date at all is only counted
from the day LomboIdle first sees it.

## Commands

| Command | What it does |
|---|---|
| `lombo-idle doctor` | Checks your settings, that Jellyfin answers, that the accounts can be read and that the state file is writable. Exit code 1 if anything fails. |
| `lombo-idle plan` | Lists idle accounts and what would happen to each. Never changes anything. |
| `lombo-idle run [--loop]` | Does it: alerts, and in `MODE=disable` disables (only when `DRY_RUN=false`). `--loop` repeats every `LOMBO_IDLE_INTERVAL_SECONDS` (a day). |
| `lombo-idle snooze NAME [--days 30]` | Leaves one account alone for a while (someone on a long trip). |
| `lombo-idle unsnooze NAME` | Ends a snooze. |

How an account is judged idle, and what each line of `plan` means: [docs/how-it-works.md](docs/how-it-works.md). What it can change and what stops a mistake: [docs/security.md](docs/security.md).

## Settings

Everything is an environment variable, listed with defaults in [.env.example](.env.example). More in
[docs/setup.md](docs/setup.md).

| Setting | Default | What it does |
|---|---|---|
| `LOMBO_IDLE_MODE` | `report` | `report` only alerts. `disable` also disables idle accounts (Jellyfin's "Disable this user"; you can turn it back on). |
| `LOMBO_IDLE_INACTIVE_DAYS` | `60` | Days without activity before an account is idle. |
| `LOMBO_IDLE_WARN_DAYS` | `0` | In `disable` mode, alert "will be disabled in N days" this many days first. |
| `LOMBO_IDLE_MAX_DISABLE_PER_RUN` | `3` | At most this many disables per run; the rest wait for the next one. |
| `LOMBO_IDLE_IGNORE_USERS` | empty | Names that are never listed, comma-separated. |

## What stays the same in 0.x

Nothing is promised yet: settings and output may change before 1.0, and the release notes will say so.
The safety rules will not loosen: admins never touched, the per-run cap, the half-the-accounts guard, report mode by default.

## What is not verified

- **It has run against a throwaway Jellyfin 12.4 only** (`test/real-jellyfin/run.sh`), with test accounts whose
  activity dates were written into its database. Not yet on a server in use, nor on other Jellyfin versions.
- **What counts as activity** is Jellyfin's `LastActivityDate` and `LastLoginDate`. On 12.4 a sign-in and a client's
  session reports (the app starting, playback) move it; plain browsing calls with an old sign-in did not in a short
  test. Real apps send session reports when they open, but this was not checked app by app.
- **Accounts that sign in through a plugin** (LDAP, single sign-on) were not tested.
- Webhook delivery was tested only against a fake receiver, not Discord or Slack.

## FAQ

**Is it safe to try?** Yes. The defaults are dry run and report only, and `plan` never changes anything.

**Can it lock me out?** No. Administrators are never listed, and the account is read again just before a disable:
if it became an administrator in between, it is left alone.

**What if the dates are wrong?** When more than half of the non-admin accounts look idle at once, it disables nobody
and says so. That usually means the data is wrong (a restored database), not that half your people left.

**How do I undo a disable?** Dashboard > Users > the person > untick "Disable this user". Re-enabling does not change
their activity date, so the next run would disable them again until they sign in: snooze them at the same time
(`lombo-idle snooze NAME`).

**Does it delete anything?** No. It only ever sets `IsDisabled` on an account's policy.

**Can I get ntfy, Gotify or email?** Point the webhook at a bridge such as Apprise. The message is sent as JSON with
the text under `content` and `text`.

## Go further

The quick start above is the whole app; nothing here is needed to use it. When you want more:

- **Tune it:** every setting is in [Settings](#settings) and [.env.example](.env.example).
- **Change what it does:** open this repository in a coding agent and ask for the change; its `adapt` skill
  (`.claude/skills/adapt/`) keeps the safety checks in place. How the code is laid out: [docs/architecture.md](docs/architecture.md).
- **Wire it into a whole server**, next to the other Lombo-Forge apps, the way the author's is:
  [the map](https://github.com/Lombo-Forge/lombo/blob/main/docs/integrate.md).

## Contributing and licence

Contribution, security and conduct rules come from the [Lombo-Forge organisation](https://github.com/Lombo-Forge/.github). Licensed under [GPL-3.0](LICENSE). Credits are in [NOTICE.md](NOTICE.md). Not affiliated with or endorsed by the Jellyfin project.
