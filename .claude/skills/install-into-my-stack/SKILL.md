---
name: install-into-my-stack
description: Help a user install LomboIdle next to their own Jellyfin server and verify it with doctor. Use when someone asks to set it up, install it, or add it to their compose file or server.
---

# Install LomboIdle into the user's stack

Ask, one question at a time, and use their answers (never assume a layout):

1. **How do you run Jellyfin?** Docker compose, a single `docker run`, or installed directly on the machine?
   - Compose: add the `lombo-idle` service from `compose.example.yaml` to their file and join Jellyfin's network, so the URL can be `http://<jellyfin service name>:8096`.
   - Docker run or direct install: use the machine's address and port instead, e.g. `http://192.0.2.10:8096` (use their real one, only in their own `.env`).
2. **Create an API key:** Jellyfin, Dashboard, API Keys, +. Name it after the app. One key per app.
3. **Data folder:** `mkdir data && sudo chown 999 data` next to the compose file (state: first-seen days, snoozes, warnings).
4. **Optional alerts:** do they have a Discord, Slack or similar webhook? Leave `LOMBO_IDLE_WEBHOOK_URL` empty if not.
5. **Shared accounts:** which accounts must never be listed (a living-room TV, a kiosk)? Put them in `LOMBO_IDLE_IGNORE_USERS`.
6. **Write `.env`** from `.env.example`. Keep `LOMBO_IDLE_DRY_RUN=true` and `LOMBO_IDLE_MODE=report`. `.env` is git-ignored; never print the key back.
7. **Start it and run the check:** `docker compose up -d`, then `docker compose exec lombo-idle lombo-idle doctor`. Every line must say `ok`.
8. **Show what it would do:** `lombo-idle plan`. Walk through the output with the user (each line kind is in `docs/how-it-works.md`).
9. **Go live only when they say so:** set `LOMBO_IDLE_DRY_RUN=false` (alerts only), restart, and tell them where the logs are
   (`docker compose logs lombo-idle`). `LOMBO_IDLE_MODE=disable` locks people out: suggest `LOMBO_IDLE_WARN_DAYS=7`, a few
   weeks of report mode first, and read `plan` together before switching (`docs/setup.md`, "Going from report to disable").

If `doctor` fails, read the `troubleshoot` skill.
