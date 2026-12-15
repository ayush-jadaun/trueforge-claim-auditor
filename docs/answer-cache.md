# Answer cache

The launcher is a **single-user, local process**. Redis is an optional optimization; it is never the source of truth for a payment, approval or filing. The app distinguishes an answer replay from a model provider's prompt-cache token count.

## Run locally

1. Install the optional dependencies: `python -m pip install -e ".[cache]"`.
2. Start Docker and run `docker compose -f compose.cache.yaml up -d --wait`, or use an existing dedicated Redis instance. The Compose service publishes only on loopback, disables disk persistence and evicts least-recently-used entries at 64 MB.
3. Set `REDIS_URL=redis://127.0.0.1:6379/0` in `.env`. Restart `python -m claimaudit.server`. If the tool server and launcher run separately, give both the same settings and case directory.
4. Open **Settings → Answer cache** or `GET /api/cache`. A hit is labelled in chat. **Ask again** or **Re-audit live** passes `fresh: true` to `POST /api/runs`, bypassing the answer lookup. A successful fresh answer can replace the previous one.
5. For an uncached rehearsal or judging, set `JUDGE_MODE=1` and restart both processes. This disables application reads and writes, including the local policy cache and tool memoization. It does not change provider-side token accounting.

Use `docker compose -f compose.cache.yaml down` to stop the optional service. If Redis is missing, unavailable or returns invalid data, claim requests run normally; only policies have a local fallback.

## Request flow

```text
POST /api/runs → reserve claim or policy in the launcher
     ├─ identical in-flight request → return existing run ID
     ├─ different active request for that selection → 409 with active run
     └─ standalone read → fingerprint inputs → Redis → local fallback (policy only)
            ├─ valid hit → done, cached=true, no session, zero model tokens
            └─ miss / bypass → TrueForge → tools → check evidence and fingerprint → save if safe
```

The lock protects only the reservation, not Redis, files or inference. Deduplication is per launcher, not distributed. Context-dependent follow-ups stay inside the original conversation and do not become reusable answers. Independent lookups can start a new run for the same selection. A saved answer has no conversation history; the next message starts a new session or another lookup.

| Entry | Lifetime | Replay rule |
|---|---:|---|
| Policy question | 24 hours | Successful reads of the selected policy only |
| Policy summary / definition on the lightweight route | 7 days | Same policy and instructions |
| Claim question / bill lookup | 30 minutes | Same case, successful read tools, numeric evidence checks |
| `Audit claim <id>` | 1 hour | Completed no-action audit, matching saved audit artifact; return only the tool card and report |
| What-if tool | 30 minutes | Same inputs and parameters; a hypothetical result cannot authorize a filing |
| PDF preview parse | 24 hours | Valid rows only; saving always reparses and checks the approval's review ID |

Only one-turn completed sessions with matching read calls and results can populate the answer cache. A question, approval, denial, stopped audit, unsupported tool, missing evidence or error disqualifies the answer. Actionable audits run live. An ordinary read-only question may describe a shortfall but cannot initiate an action. Writes and the filing verifier always use the live files. A tool cache hit inside a live session does not imply zero model tokens.

## Invalidation and privacy

Keys use SHA-256 over the normalized question, selection, task, supplied context, instructions, policy files and Python audit code. Claim entries also include case directory, file names and contents (including bills, settlements, facts, category overrides and replies), plus the outbox index. `audit.json` is an output, so audit-backed answers check its digest separately. The launcher compares the source fingerprint before and after live work and again on replay. Changing any policy can invalidate unrelated answers; this favors correctness over maximizing hits.

Redis values are encrypted and authenticated with Fernet and bound to their key. By default each process creates a temporary key, so restarting produces a cold Redis cache. For reuse across trusted processes configure the same dedicated `ANSWER_CACHE_KEY` (a Fernet key) and `ANSWER_CACHE_SCOPE`. Use separate keys and scopes for different owners. Do not reuse provider keys, commit credentials or expose Redis publicly. The existing local fallback stores up to 200 policy answers in `.cache/policy_answers.json` in plaintext; claim answers are never written there. Expiration prevents replay, not immediate deletion of local files.

This is not a multi-tenant authorization mechanism. A hosted deployment would need authenticated user identity, access checks before cache reads, tenant-specific storage and distributed coordination for concurrent work.

## Measurement and verification

`GET /api/cache` reports process-local hits, misses, saved token estimates, tool hits and cache errors. The hit ratio excludes bypasses. Optional `CACHE_PRICES_USD` is a JSON object keyed by the exact model ID. Each value supplies `input`, `output` and, when applicable, `cached` prices in USD per million tokens. The estimate uses the original successful attempt, not failed retries. The UI reports only priced hits; it does not assume a provider rate.

Run `python -m pytest -q tests/test_answer_cache.py tests/test_chat_scope.py` with the cache extra installed. For a live check, ask a policy question twice and repeat a no-action audit. Verify that the second run shows the cache source and has no session ID. Change a synthetic bill and confirm a miss. Deny a proposed grievance, repeat the audit and verify that the old decision is never replayed. Stop Redis and confirm a claim lookup still creates a live session.
