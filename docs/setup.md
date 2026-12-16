# Setup and operations

Choose one stack. Both read the same host claim folders, but sessions, policy imports and mock outboxes are separate. Do not run the same claim in both stacks at once.

| Stack | App | TrueForge | Offline score |
|---|---|---|---|
| [Docker](#docker) | [localhost:4173](http://localhost:4173) | [localhost:18790](http://localhost:18790) | `docker compose run --rm score` |
| [Native](#native) | [localhost:3000](http://localhost:3000) | [localhost:8790](http://localhost:8790) | `python -m claimaudit.score` |

From the repository root, copy `.env.example` to `.env` only for a new installation. Choose [one primary model](../README.md#model-routing) and fill in its provider settings. Leave unused slots empty. Use plain `NAME=value` lines without quotes. Keep provider keys and the launcher approval code private.

## Docker

Use Docker Desktop in Linux-container mode or Docker Engine with Compose v2 or later. This stack is for local use only. It needs no host Python, Node.js or Redis server.

1. Run `docker compose up -d --build --wait`. The first build downloads the Python dependencies and the pinned TrueForge package. Later builds reuse the dependency layers.
2. Run `docker compose ps -a`. Five services should be healthy. The optional `score` profile is not part of startup. `setup` is a one-shot job; `Exited (0)` is expected.
3. Open [the app](http://localhost:4173) and [TrueForge](http://localhost:18790). For an approval, read the current local code privately with `docker compose logs launcher`. Do not share the logs or put the code in `.env`.

### State and isolation

- `docs/fanout.json` is mounted read-only for the historical comparison at `/api/fanout`. It is not a live benchmark.
- `./cases` is mounted read/write. Add synthetic claims to the host folder as usual, or upload them in the app; an uploaded claim is written to the same folder. Audits and approved changes are visible in the host folder. Do not run the same claim concurrently from Docker and a native launcher.
- Docker volumes hold the independent TrueForge database, shared connector token and local policy fallback, custom policy imports, and mock outbox. Native sessions, approvals, imports and mock filings are not migrated. Treat volumes as sensitive. Avoid mounting an existing Windows TrueForge database while it is open.
- Only setup reads the host `.env` file, mounted read-only. The runtime receives the configured Azure endpoint for its outbound host list; model credentials are registered through the SDK. The build context excludes `.env`, tokens, case data and local run evidence.
- Schedules are created paused to avoid background model charges. Enable them in the Docker TrueForge console if needed. Existing schedules are left unchanged on subsequent starts.
- Redis uses 64 MB with LRU eviction and no disk persistence. The default encryption key is per process; never rely on a warm cache after restart. `REDIS_URL` is set internally. Do not run `compose.cache.yaml` alongside this stack. Set `JUDGE_MODE=1` in `.env` and rerun `docker compose up -d --wait` to disable cache reuse for judging.

### Verify and operate

Run `docker compose run --rm score` after building the stack. This offline container has networking disabled and mounts `tests/cases/` read-only. It prints a case-by-case score and exits. The live agent containers do not mount the expected answers.

From the host, `python scripts/check_docker.py` checks health, cache mode, model registration, case listing and the TrueForge proxy. Add `--live` to spend credits on a read-only policy question and verify that the repeat uses Redis with no session or model tokens. The live check requires caching enabled.

- Check cache: open [cache statistics](http://localhost:4173/api/cache) or **Settings → Answer cache**.
- Check initialization: `docker compose logs setup`. After changing provider keys, rerun `docker compose run --rm setup`. Use `docker compose up -d --build --wait` for code or model-selection changes.
- Stop without deleting data: `docker compose down`. Start again: `docker compose up -d --wait`. Do not use `down -v` unless you intend to delete all Docker-managed data.
- If you see a port conflict, free ports 4173 and 18790. Changing the app origin also requires updating the launcher's origin allowlist.

## Native

Install Python 3.10+, Node.js 22.14+ and npm. Use the environment you configured above. These examples use a POSIX shell. On Windows, activate with `.venv\Scripts\Activate.ps1`.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
npm --prefix web ci
```

Start these in separate terminals, with the virtual environment active for Python:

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

Open [the app](http://localhost:3000) and [TrueForge](http://localhost:8790). The first terminal serves the MCP endpoint on 8000, the email tools' MCP endpoint on 8001 and the launcher on 8765. Keep its approval code private. The launcher can create an inline agent when the registered spec is stale. Re-register after changing models, tools or instructions so direct TrueForge runs match the code.

`--schedule-paused` creates missing schedules without enabling them. `--schedule` explicitly updates the two schedules, resetting the inbox to paused and escalation to active. A scheduled model run can spend credits.

### Optional Redis for native runs

Install `python -m pip install -e ".[cache]"`. Use an existing private Redis or `docker compose -f compose.cache.yaml up -d --wait`. Set `REDIS_URL=redis://127.0.0.1:6379/0` and restart the tools and launcher. Without Redis, policy answers alone have a local fallback. Stop the standalone Redis service with `docker compose -f compose.cache.yaml down`. Do not run it alongside the full stack.

### Native checks

- `python -m claimaudit.score` uses the 21 published fixtures. `python -m scripts.verify --count 1000 --seed 161226` adds holdouts, reliability fixtures, pytest and generated comparisons. Install the cache extra for the complete cache tests.
- `npm --prefix web test` runs Vitest. `npm --prefix web run build` creates the production bundle.
- The native preflight and reset commands are **not read-only**. See [dry run](dry-run.md) before using them.

See [architecture and cache rules](architecture.md) for what is stored and [the demo checklist](dry-run.md) for preflight and judge mode.
