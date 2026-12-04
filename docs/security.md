# Security notes

## Contents

- [What it changes](#what-it-changes)
- [What it trusts](#what-it-trusts)
- [What stops a mistake](#what-stops-a-mistake)
- [The files it writes](#the-files-it-writes)
- [Limits of this design](#limits-of-this-design)

This is the author's own threat model. There has been no independent review.

## What it changes

One thing only: the `IsDisabled` field of a Jellyfin account's policy, and only when `LOMBO_IDLE_MODE=disable`
and `LOMBO_IDLE_DRY_RUN=false`. It reads the whole policy, changes that one field and posts it back. It never
deletes an account, never changes a password and never re-enables anyone. It has no web server and listens on no port.

## What it trusts

- **The API key.** A Jellyfin API key has full admin rights. Whoever can read `.env` or the container's environment
  can do anything to the server, with or without this app. Keep the file readable by its owner only.
- **Jellyfin's activity dates** (`LastActivityDate`, `LastLoginDate`). If they are wrong, the decision is wrong; see
  the guard below.
- **The webhook URL.** Alerts carry account names. Send them only somewhere you would show those names.

## What stops a mistake

- Administrators, accounts already disabled and names in `LOMBO_IDLE_IGNORE_USERS` are never touched.
- An account with no date at all, and no first-seen date in the state file, is never flagged.
- At most `LOMBO_IDLE_MAX_DISABLE_PER_RUN` (default 3) accounts are disabled per run.
- When more than half the enabled non-admin accounts look idle, nothing is warned or disabled and a "Refused"
  alert is sent: that is far more likely a data problem than real idleness.
- With `LOMBO_IDLE_WARN_DAYS` set, an account must have been warned at least that long before it is disabled.
- `plan` never changes anything and never writes the state file.

## The files it writes

The state file (`LOMBO_IDLE_STATE_FILE`, default `/data/state.json`) and a lock file next to it. They hold Jellyfin
user ids, first-seen dates, snoozes and which alerts were sent; no passwords, tokens or keys.

## Limits of this design

- Jellyfin updates `LastActivityDate` when an app opens a session or plays something, not on every page read.
  An account used only through an old token for plain reads can look idle.
- Accounts that sign in through LDAP or single sign-on have not been tested.
- Re-enabling an account does not reset its date: snooze it when you re-enable it, or the next run disables it again.
