# Native setup

Use this instead of [Docker](docker.md). Install Python 3.10+, Node.js 22.14+ and npm. Work from the repository root. The commands below use a POSIX shell; on Windows, activate with `.venv\Scripts\Activate.ps1`. Copy the template only for a new installation.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
cp .env.example .env
npm --prefix web ci
```

Fill in `.env` as in the [model table](../README.md#model-routing). Only one primary model is required. Leave optional slots blank if not configured. Start these in separate terminals, with the virtual environment active for Python:

```bash
python -m claimaudit.server
python -m scripts.start_trueforge
```

Once both are listening, use a third terminal with the same environment:

```bash
python scripts/setup_models.py
python scripts/setup_agent.py --schedule-paused
npm --prefix web run dev
```

Open [the app](http://localhost:3000) and [TrueForge](http://localhost:8790). The first terminal serves the MCP endpoint on 8000 and the launcher on 8765. Keep its approval code private. The launcher can create an inline agent when the registered spec is stale. Re-register after changing models, tools or instructions so direct TrueForge runs match the code.

`--schedule-paused` creates missing schedules without enabling them. `--schedule` explicitly updates the two schedules, resetting the inbox to paused and escalation to active. A scheduled model run can spend credits.

## Optional cache

Install `python -m pip install -e ".[cache]"`. Use an existing private Redis or `docker compose -f compose.cache.yaml up -d --wait`. Set `REDIS_URL=redis://127.0.0.1:6379/0` and restart the tools and launcher. Without Redis, policy answers alone have a local fallback. See [cache behavior](answer-cache.md).

## Checks

- `python -m claimaudit.score` uses the 21 published fixtures. `python -m scripts.verify --count 1000 --seed 161226` adds holdouts, reliability fixtures, pytest and generated comparisons. Install the cache extra for the complete cache tests.
- `npm --prefix web test` runs Vitest. `npm --prefix web run build` creates the production bundle.
- The native preflight and reset commands are **not read-only**. See [dry run](dry-run.md) before using them.
