---
name: adapt
description: Change LomboIdle's rules, thresholds, settings or alerts without breaking it. Use when the user wants different behaviour, a new setting, a new Jellyfin call or a different alert target.
---

# Adapt LomboIdle

1. **Change a rule:** who is idle is `find()` in `core.py`, what happens to them is `decide()`, the alert text is
   `message()`. Write the test first in `tests/test_core.py` with plain data, watch it fail, then change the code. Keep
   `core.py` free of network, disk and clock; pass what it needs in. Update `docs/architecture.md` (the contract).
2. **Add a setting:** read and validate it in `config.py` (the error must name the variable), add a
   commented line to `.env.example`, and add it to `SETTINGS` and a test in `tests/test_app.py` for a bad value.
3. **Add a Jellyfin call:** add a method to `jellyfin.py`, the path to the fake in `tests/conftest.py`,
   and a test. Confirm the call against a throwaway Jellyfin before relying on it.
4. **Change alerts:** `notify.py` posts JSON to a webhook. For a service that needs a different body,
   put a small bridge in front of it, or add a second function and keep `send()` as is.
5. **Run:** `pytest -q` and `sh scripts/leak-check.sh`. Both must pass.
6. **Stay safe:** a change must leave `DRY_RUN` true and `MODE` report by default, `plan` read-only, administrators
   untouched, a missing date "not idle", and the cap and the more-than-half guard in place. Anything that changes
   what gets disabled is checked with `sh test/real-jellyfin/run.sh` (a throwaway Jellyfin, never a real server).
