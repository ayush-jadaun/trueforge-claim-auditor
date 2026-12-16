# BimaAudit documentation

Start with the [one-page brief](brief.pdf) or [run a sample claim](../README.md). Use synthetic data only.

**Final presentation:** [Six-page slides PDF](presentation/BimaAudit-slides.pdf) (slides 2–7 of the [seven-slide PowerPoint](presentation/BimaAudit-7-slides.pptx); slide 1 is the cover, shown only in the room) · [Preview](presentation/BimaAudit-7-slides-preview.png). The legacy `build_deck.py` does not generate this version.

## Run and evaluate

| Task | Guide |
|---|---|
| Install, start or stop the app | [Setup and operations](setup.md) · [Docker](setup.md#docker) · [Native](setup.md#native) |
| Create an unseen claim and check the answer by hand | [Judge rubric](../RUBRIC.md) · [Scored fixtures](../tests/cases) |
| Reproduce the evaluations | [Verification guide](testing-guide.pdf) · [Live results, offline scores and costs](results.md) |
| Prepare the laptop and present | [Preflight](dry-run.md) · [Six-minute demo and Q&A](demo-script.md) |

## Understand the implementation

- [System architecture](architecture.md) covers service boundaries, the [32 MCP tools](architecture.md#mcp-tools), [approval rules](architecture.md#approval-and-delivery), [Redis cache](architecture.md#answer-cache) and [launcher API](architecture.md#launcher-api).
- [Web app](../web/README.md) explains screens, routes, proxy behavior and approval controls.
- [Regulatory review](regulatory-review.md) distinguishes current sources from historical assumptions used for synthetic comparisons.

## Historical material

The [architecture assessment](architecture-assessment-2026-12-16.md), [audit design](audit-system-design.md), [hardening report](engine-hardening.md), [reliability report](reliability-2026-12-14.md), [plans](plans) and [early designs](superpowers) describe specific revisions. Their numbers are historical, not additional independent cases. [TrueForge feedback](trueforge-feedback.md) records observations, not proof of an accepted upstream contribution.
