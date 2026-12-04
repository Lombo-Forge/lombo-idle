# AGENTS.md

Notes for an AI coding agent (or a person) working in this repo. `CLAUDE.md` pulls this file in.

## Contents

- [What this is](#what-this-is)
- [Layout](#layout)
- [Rules](#rules)
- [Test](#test)
- [Working efficiently](#working-efficiently)
- [Skills](#skills-claudeskills)

## What this is

LomboIdle is a small Python 3.12 program that runs beside a Jellyfin server. Once a day it finds accounts nobody has
used for `INACTIVE_DAYS`, alerts a webhook, and in `MODE=disable` disables them (`Policy.IsDisabled`). It locks people
out of their accounts, so **never act on doubtful data**: a missing date is "not idle", administrators are never
touched, and the cap and the guard stay. Standard library only (add a dependency only when it clearly earns its place).

## Layout

| Path | What |
|---|---|
| `src/lombo_idle/core.py` | The decisions. Pure: no network, disk or clock. `find()`, `decide()` (cap, guard, warnings), `message()`. |
| `src/lombo_idle/jellyfin.py` | The Jellyfin client: `users()`, `user()`, `set_policy()`. |
| `src/lombo_idle/state.py` | The JSON state file (first seen, snoozes, warnings, alerts) and its lock. |
| `src/lombo_idle/cli.py` | `doctor`, `plan`, `run`, `snooze`, `unsnooze`. The only place that does I/O, prints or reads the clock. |
| `src/lombo_idle/config.py` | Settings from `LOMBO_IDLE_*` environment variables. |
| `src/lombo_idle/notify.py` | Webhook alerts. |
| `tests/` | pytest, with a fake Jellyfin and webhook in `conftest.py`. |
| `test/real-jellyfin/run.sh` | The whole flow against a throwaway Jellyfin 12.4 container (needs Docker). |
| `scripts/leak-check.sh` | Fails when private or personal strings appear. CI runs it. |
| `docs/` | One topic per file, each with a `## Contents` list. |

## Rules

- **Keep `core.py` pure.** If a rule needs data, pass it in. That is what makes it testable.
- **Safe by default.** `DRY_RUN` defaults to true and `MODE` to `report`. `plan` must never change anything.
- **A disable changes one field.** Re-read the user, set `Policy.IsDisabled`, POST the whole policy back. Never post
  for an administrator. Keep the cap (`MAX_DISABLE_PER_RUN`) and the more-than-half guard.
- **Missing data never counts towards disabling** (no date, no first-seen day: not idle).
- The contracts (what `core.py` takes and returns, settings, command output, state keys) are in `docs/architecture.md`;
  change it in the same change.
- **A new setting** goes in `config.py` (validated, message names the variable), `.env.example`
  (one comment line), and `compose.example.yaml` if it needs passing through.
- **Fail with a message, not a traceback.** Wrap outside calls; the loop survives one bad round.
- **Never put private details in the repo:** real hostnames, IPs, webhook URLs, API keys, local
  paths. Use `jellyfin.example.com`, `/mnt/media`, `changeme`. `scripts/leak-check.sh` enforces it;
  patterns live in `scripts/leak-patterns.txt`.
- Plain language in docs and messages. Call a PC used for encoding a "main PC with a discrete
  graphics card". Never call anything "official" or imply the Jellyfin project made it.
- The Lombo look (every icon has the Lombo L) is in `docs/branding.md`.

## Test

```sh
pip install -e '.[dev]'
pre-commit install            # once: runs the checks below before every commit
pre-commit run --all-files    # ruff lint + format, strict mypy, file hygiene, leak check
pytest -q --cov               # tests with coverage (the gate is `fail_under` in pyproject.toml)
```

These are the same checks CI runs (one config: `.pre-commit-config.yaml` and `pyproject.toml`), so what passes
locally passes there. The tooling is the same in every Lombo-Forge repo: ruff for lint and format, strict mypy,
pytest. Do not loosen a rule to make a change pass; fix the code, or say why in a comment next to a narrow `noqa`.

Without Python installed: `docker run --rm -v "$PWD:/w" -w /w python:3.12-slim sh -c "pip install -q -e '.[dev]' && pytest -q"`.
Tests use a fake server; before claiming a Jellyfin behaviour works, check it against a throwaway
Jellyfin container, never someone's real server: `sh test/real-jellyfin/run.sh` (container `lf-idle-jellyfin`,
port 18104, removed on exit).

## Working efficiently

- Optional tools that live in your own profile, not in this repo. Skip any you do not have.
- Graphify: build the code-only graph with `graphify update .` (never `/graphify .`, which costs tokens) and run
  `graphify query "<question>"` before grepping. `graphify-out/` is generated and gitignored; INFERRED edges are guesses.
- Ponytail: the smallest change that fully solves the task. Keep diffs small and focused.

## Skills (`.claude/skills/`)

- `install-into-my-stack`: help a user put the app into their setup and run `doctor`.
- `troubleshoot`: read `doctor` output and logs.
- `adapt`: change the rules, thresholds or settings safely.
