# Troubleshooting

## Contents

- [Start with doctor](#start-with-doctor)
- [Common problems](#common-problems)
- [Reporting a bug](#reporting-a-bug)

## Start with doctor

`lombo-idle doctor` prints one line per check. Every line should say `[ ok ]`.

## Common problems

| You see | It means | Fix |
|---|---|---|
| `[FAIL] settings: LOMBO_IDLE_X ...` (exit 2) | A setting is missing or invalid. The message names it. | Fix that variable in `.env`; restart the container. |
| `Jellyfin reachable: ... <urlopen error>` | The app cannot reach Jellyfin at that URL. | Inside the container the URL is not the one in your browser. Use the compose service name or the machine's LAN address. |
| `API key accepted: /System/Info: HTTP 401` | Jellyfin refused the key. | Create a new key (Dashboard > API Keys) and update `.env`. |
| `state file writable: ... Permission denied` | The `/data` folder is not writable by the container user (uid 999). | `sudo chown 999 data`, or set `LOMBO_IDLE_STATE_FILE` to a writable path. |
| Someone you expected is missing from `plan` | Admin, disabled, ignored or snoozed (see the `Skipped:` line), or used within `INACTIVE_DAYS`. | Check their dates in Dashboard > Users > Activity, or `GET /Users`. |
| "N account(s) have no activity date yet" | Never-used accounts that `run` has not seen. | Normal on a fresh install: `run` records them and counts from that day. |
| `[HOLD] N of M accounts look idle` | The guard: more than half look idle, so nothing is disabled. | Check the dates in Jellyfin. If they are right, snooze or ignore some accounts, or disable a batch by hand. |
| `hold ... over the cap` | More idle accounts than `MAX_DISABLE_PER_RUN`. | Nothing to fix: the next run continues. |
| `Could not disable NAME: [FAIL] ... HTTP 4xx` | Jellyfin refused the policy change. | Check that the key is an API key from Dashboard > API Keys (they have admin rights), and the Jellyfin log. |
| A person you re-enabled was disabled again | Their activity date is still old. | Snooze them when you re-enable them, or ask them to sign in first. |
| `another run or snooze is still working` | Two commands tried to write the state file at once. | Try again in a minute. |
| Doctor is fine but nothing alerts | Dry run is on, the webhook is empty, or there is nothing new. | Run `plan`. Each idle account is reported once, not every day. |
| `webhook failed` | The webhook URL rejects the message. | Test it with `curl -X POST -H 'Content-Type: application/json' -d '{"content":"test"}' <url>`. |

## Reporting a bug

Logs: `docker compose logs --tail 100 lombo-idle`. In loop mode a failed round is logged and the next one still runs,
so look for `[FAIL]` lines. Include `doctor` and `plan` output with the key, the webhook URL and people's names removed.
