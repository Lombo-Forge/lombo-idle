---
name: troubleshoot
description: Diagnose LomboIdle problems from doctor output and logs. Use when the app fails to start, doctor shows FAIL, alerts do not arrive, or it does nothing.
---

# Troubleshoot LomboIdle

Start with `lombo-idle doctor`, then `lombo-idle plan`. Each line says what failed. The full table, including the guard
(`[HOLD] N of M accounts look idle`), the cap and "someone is missing from plan", is in `docs/troubleshooting.md`.

| You see | It means | Fix |
|---|---|---|
| `[FAIL] settings: LOMBO_IDLE_X ...` (exit 2) | A setting is missing or invalid. The message names it. | Fix that variable in `.env`; restart the container. |
| `Jellyfin reachable: ... <urlopen error>` | The app cannot reach Jellyfin at that URL. | From inside the container the URL is not the one in your browser. Use the compose service name or the machine's LAN address; check the port and the shared network. |
| `API key accepted: /System/Info: HTTP 401` | Jellyfin refused the key. | Create a new key (Dashboard, API Keys) and update `.env`. |
| `HTTP 404` on a path | Your Jellyfin version has no such endpoint. | Check `https://your-server/api-docs/swagger`; adjust `jellyfin.py`. |
| `state file writable: ... Permission denied` | `/data` is not writable by uid 999. | `sudo chown 999 data`. |
| Someone expected is not listed | Admin, disabled, ignored, snoozed, recently active, or never used and not yet seen by `run`. | Read the `Skipped:` line and `docs/how-it-works.md`. |
| A re-enabled person was disabled again | Re-enabling does not change their activity date. | `lombo-idle snooze NAME` when re-enabling. |
| Doctor is fine but nothing alerts | Dry run is on, the webhook is empty, or nothing is new (each account is reported once). | Run `plan`. Set `LOMBO_IDLE_DRY_RUN=false` only when ready. Check the webhook line in `doctor`. |
| `webhook failed` | The webhook URL rejects the message. | Test it with `curl -X POST -H 'Content-Type: application/json' -d '{"content":"test"}' <url>`. |

Logs: `docker compose logs --tail 100 lombo-idle`. In loop mode a failed round is logged and the next
one still runs, so look for `[FAIL]` lines. When you report a bug, include `doctor` output with the
key and webhook URL removed.
