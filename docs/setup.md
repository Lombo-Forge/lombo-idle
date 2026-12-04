# Setup

## Contents

- [What you need](#what-you-need)
- [Steps](#steps)
- [Going from report to disable](#going-from-report-to-disable)
- [Webhooks](#webhooks)
- [Running without Docker](#running-without-docker)

## What you need

- Jellyfin (checked on 12.4) and an API key for LomboIdle (Dashboard > API Keys > +). The key must be an admin key:
  Jellyfin's API keys are, and LomboIdle needs it to read every account and to change a policy.
- Optional: a webhook URL (Discord, Slack, or a bridge such as Apprise for ntfy, Gotify or email).
- A folder for the state file, mounted at `/data`.

## Steps

1. Copy `.env.example` to `.env` and fill in `LOMBO_IDLE_JELLYFIN_URL` and `LOMBO_IDLE_JELLYFIN_API_KEY`.
2. Make the data folder writable by the container user: `mkdir data && sudo chown 999 data`.
3. `docker compose -f compose.example.yaml up -d`.
4. `docker compose -f compose.example.yaml exec lombo-idle lombo-idle doctor` and fix every `[FAIL]`.
5. `... exec lombo-idle lombo-idle plan` to see who it would list. Nothing is sent or changed.
6. Add shared or kiosk accounts to `LOMBO_IDLE_IGNORE_USERS`.
7. Set `LOMBO_IDLE_DRY_RUN=false` and restart to get alerts (still report only).

## Going from report to disable

1. Keep it running in report mode for at least `INACTIVE_DAYS`, so accounts that were never used have a first-seen
   date and the list matches what you expect.
2. Set `LOMBO_IDLE_WARN_DAYS=7` (or more) so you hear about an account before it goes, and can snooze it
   (`lombo-idle snooze NAME`) or tell the person.
3. Set `LOMBO_IDLE_MODE=disable`, run `plan`, and read every `disable` and `warn` line.
4. Restart. Disabled accounts can be turned back on in Dashboard > Users; snooze them at the same time, or the next run
   disables them again before they have signed in.

## Webhooks

The message is posted as JSON with the text under both `content` (Discord) and `text` (Slack and compatible). Send
to ntfy, Gotify or email through a bridge. No service is built in.

## Running without Docker

```sh
pip install .
export LOMBO_IDLE_JELLYFIN_URL=http://localhost:8096 LOMBO_IDLE_JELLYFIN_API_KEY=...   # see .env.example
export LOMBO_IDLE_STATE_FILE=$HOME/.local/state/lombo-idle/state.json
lombo-idle doctor
lombo-idle run --loop
```

Or run `lombo-idle run` once a day from cron or a systemd timer instead of `--loop`.
