# Run BimaAudit in Docker

Use Docker Desktop in Linux-container mode or Docker Engine with Compose v2 or later. This stack is for local use only. It needs no host Python, Node.js or Redis server.

1. From the repository root, copy `.env.example` to `.env` only on a new machine. Set `MODEL_1` and the corresponding provider settings. Set `MODEL_2`, `MODEL_3` and `EASY_MODEL` only for models you have configured. Use simple `NAME=value` lines without quotes. Provider registration reads the file at startup.
2. Run `docker compose up -d --build --wait`. The first build downloads the Python dependencies and the pinned TrueForge package. Later builds reuse the dependency layers.
3. Run `docker compose ps -a`. Five services should be healthy. The optional `score` profile is not part of startup. `setup` is a one-shot job; `Exited (0)` is expected.
4. Open [the app](http://localhost:4173) and [TrueForge](http://localhost:18790). For an approval, read the current local code privately with `docker compose logs launcher`. Do not share the logs or put the code in `.env`.

```text
Browser → 127.0.0.1:4173 → web (Nginx + built React app)
                            ├─ /api/ → launcher:8765 → trueforge:8790 → mcp:8000
                            └─ /tf/  → trueforge:8790
Browser → 127.0.0.1:18790 → TrueForge console
launcher + mcp → redis:6379 (answer and tool cache)
setup → TrueForge providers, connector, agents and paused schedules
```

Only the two browser ports are published. The launcher, MCP and Redis services are internal. The browser uses one origin for both APIs. The MCP service still requires the connector header. The server and launcher use the same Python image and share the claim data, policy imports and mock outbox. TrueForge runs in standalone mode with SQLite. Redis is for BimaAudit caching, not TrueForge's internal job queue.

## State and isolation

- `docs/fanout.json` is mounted read-only for the historical comparison at `/api/fanout`. It is not a live benchmark.
- `./cases` is mounted read/write. Add synthetic claims to the host folder as usual. Audits and approved changes are visible in the host folder. Do not run the same claim concurrently from Docker and a native launcher.
- Docker volumes hold the independent TrueForge database, shared connector token and local policy fallback, custom policy imports, and mock outbox. Native sessions, approvals, imports and mock filings are not migrated. Treat volumes as sensitive. Avoid mounting an existing Windows TrueForge database while it is open.
- Only setup reads the host `.env` file, mounted read-only. The runtime receives the configured Azure endpoint for its outbound host list; model credentials are registered through the SDK. The build context excludes `.env`, tokens, case data and local run evidence.
- Schedules are created paused to avoid background model charges. Enable them in the Docker TrueForge console if needed. Existing schedules are left unchanged on subsequent starts.
- Redis uses 64 MB with LRU eviction and no disk persistence. The default encryption key is per process; never rely on a warm cache after restart. `REDIS_URL` is set internally. Do not run `compose.cache.yaml` alongside this stack. Set `JUDGE_MODE=1` in `.env` and rerun `docker compose up -d --wait` to disable cache reuse for judging.

## Verify and operate

Run `docker compose run --rm score` after building the stack. This offline container has networking disabled and mounts `tests/cases/` read-only. It prints a case-by-case score and exits. The live agent containers do not mount the expected answers.

From the host, `python scripts/check_docker.py` checks health, cache mode, model registration, case listing and the TrueForge proxy. Add `--live` to spend credits on a read-only policy question and verify that the repeat uses Redis with no session or model tokens. The live check requires caching enabled.

- Check cache: open [cache statistics](http://localhost:4173/api/cache) or **Settings → Answer cache**.
- Check initialization: `docker compose logs setup`. After changing provider keys, rerun `docker compose run --rm setup`. Use `docker compose up -d --build --wait` for code or model-selection changes.
- Stop without deleting data: `docker compose down`. Start again: `docker compose up -d --wait`. Do not use `down -v` unless you intend to delete all Docker-managed data.
- If you see a port conflict, free ports 4173 and 18790. Changing the app origin also requires updating the launcher's origin allowlist.
