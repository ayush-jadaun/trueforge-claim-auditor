# Documentation map

| Need | Start here |
|---|---|
| Run a claim | [Quick start, samples and expected outcomes](../README.md) |
| Write an unseen case | [Hand-scoring rubric](../RUBRIC.md) · [21 cases and expected answers](../tests/cases) |
| Reproduce the checks | [Test guide](testing-guide.pdf) · [Results, costs and limitations](results.md) |
| Prepare the laptop | [Docker](docker.md) · [Native](native.md) · [Pre-freeze checklist](dry-run.md) |
| Run the timed demo | [Six-minute script and Q&A](demo-script.md) |
| Understand the system | [Tools, actions and APIs](workflows.md) · [Redis design](answer-cache.md) · [Web routes](../web/README.md) |
| Interpret the policy comparison | [Regulatory sources and limits](regulatory-review.md) |

## Repository layout

- `agent/` contains the instructions for the audit, batch and escalation agents. `scripts/setup_agent.py` constructs the TrueForge manifests. `claimaudit/routing.py` builds the constrained read-only sessions.
- `claimaudit/` implements loading, calculation, settlement comparisons, evidence rendering, the MCP tools and the launcher. `policies/` holds fictional rules and wording samples.
- `cases/` contains runnable examples. `tests/cases/` is the scored fixture set; `evaluation/` contains separate holdouts, replay inputs and historical measurements. Never give a judge case its expected answer as input.
- `web/` contains the React app. `compose.yaml` and `docker/` define the full local stack. `scripts/` contains setup, evaluation and rehearsal utilities.

## Historical material

The [architecture assessment](architecture-assessment-2026-12-16.md), [audit design](audit-system-design.md), [hardening report](engine-hardening.md), [reliability report](reliability-2026-12-14.md), [plans](plans) and [early designs](superpowers) describe specific revisions. Their numbers are historical, not additional independent cases. [TrueForge feedback](trueforge-feedback.md) records observations, not proof of an accepted upstream contribution.
