# Agent instructions

Repo-wide rules for any AI coding agent (Claude Code, etc.) working in this repository.

## No AI attribution in git or GitHub

When committing, pushing, opening or merging pull requests, or writing any
repository content, **do not add AI/Claude attribution of any kind**. Specifically:

- **No** `Co-Authored-By: Claude ...` (or any AI co-author) trailer in commit messages.
- **No** "🤖 Generated with Claude Code" line or Claude icon/emoji in commit
  messages, PR titles, or PR descriptions.
- **No** links to Claude/Anthropic tooling in commit or PR text.

Keep commit messages and PR descriptions to the actual change and its rationale
only. The work is authored by the repository's human contributors; commits and
PRs must reflect that and nothing else.

## Keep the documents up to date

When you add a feature or change how something works, update the documents in
the same piece of work. If no document covers it yet, add it to the right one.

- **Setup, commands, models, tools, API routes or behaviour:** `README.md`.
- **Screens, routes or buttons in the web app:** `web/README.md`.
- **Anything that changes the demo:** `docs/demo-script.md`, `docs/dry-run.md`
  and `docs/testing-guide.html`.
- **Audit rules or input formats:** `RUBRIC.md`. After a keyword change, also
  run `python -m scripts.sync_rubric`.
- **Claims made to the judges:** `docs/brief.html` and the slides
  (`docs/presentation/build_deck.py`).

Check every statement against the code. Only quote test counts, costs and
timings that were actually measured, and say when and on which model. Rebuild
the PDF or PPTX when its source changes. Leave dated reports and plans as they
are, because they record what was true at the time.

## Forge-a-thon Finale rules

These come from the organisers' brief, "Forge-a-thon Finale: Problem Statement
and Judging". Check every change against them. If a request would break one,
say so before doing it.

### Dates

- **Code freeze: 16 Dec 2026, 11:00 AM IST.** Commits after this are not judged.
- After the freeze, do not change code, prompts or settings. During the live run
  the team may only load the input, type the instruction, and approve or reject
  steps.
- The repo must be public and tagged `finale` at the freeze.

### The five must-haves

Missing any one makes the team ineligible for prizes. Never weaken or remove
them.

1. **Runs on TrueForge.** The agent loop runs in a TrueForge session, and the
   session (turns and tool calls) is shown in the demo.
2. **Uses tools through MCP.** At least one MCP tool reads data or takes an
   action. Answering from model knowledge alone does not qualify.
3. **A human approves anything consequential.** Any step that moves money, sends
   a message, files something or changes records waits for approval through
   TrueForge's tool approval.
4. **Every figure is traceable.** Each number in the output can be traced to its
   input (file, page, row or transaction).
5. **Works on unseen input.** The agent must handle new inputs that judges
   create from `RUBRIC.md`. Do not hard-code answers for the sample or test
   cases.

### Data, models and originality

- Use only public or synthetic data. Never use real personal financial data.
- No real money moves. Payments, trades and filings go to mock or sandbox
  systems only.
- Do not scrape anything behind a login. Respect each dataset's licence.
- **Every model call must go through TrueForge.** Do not add a direct call to
  any model provider.
- List every model used in the brief (`docs/brief.html`).
- Never commit a key. `.env.example` must contain no real keys.
- Declare reused Round 1 code, open-source projects and AI coding tools in the
  brief. This is separate from the no-attribution rule above, which covers
  commits and PRs.
- Keep the commit history honest, because judges check it. Do not rewrite
  history or backdate commits.

### What must be in the repo at the freeze

- **README:** sets the agent up in 10 commands or fewer.
- **Input card:** a paragraph in the README describing the input the agent
  takes, plus 3 sample inputs.
- **Test set:** at least 10 test cases with expected answers, and one command
  that runs them and prints the score.
- **Test-case rubric (`RUBRIC.md`):** lets a judge create a new input and work
  out the right answer by hand, without running the agent. It must cover:
  - the input format, including fields and size limits;
  - the steps to make a new case;
  - a rule for working out the right answer by hand;
  - what counts as correct (numeric tolerance and what the output must include);
  - at least 3 kinds of hard or unusual case, and what the agent does with each.
- **One-page brief (PDF):** the user and the task, how the agent works on
  TrueForge, test results, models used and known limitations.
- **Slides:** 6 or fewer, as a PDF.

### The live run

- Judges create two new inputs from `RUBRIC.md`: one normal case and one hard or
  unusual case. They hand both over at the start of the slot.
- Run them with the same instruction used for the sample inputs.
- The slot is a 6-minute presentation (hard stop) and 5 minutes of questions. A
  result counts only if it finishes before questions end, so keep the agent
  fast.
- The demo must show the TrueForge session and at least one approval step.
- On a hard case the agent must be correct or fail safely: stop, warn or ask. It
  must never guess silently or crash.
- If the team's own setup fails, a backup recording caps the live run at 7 of 20
  points.

Live run scoring (20 points):

| Score | Meaning |
| --- | --- |
| 0 | Does not run, crashes, or needs a code, prompt or settings change. |
| 7 | Finishes, but the team steps in beyond approving steps, or the normal case is mostly wrong. |
| 14 | Finishes on its own and the normal case is correct, but the hard case is wrong or handled unsafely. |
| 20 | Finishes on its own, the normal case is correct, and the hard case is correct or safely flagged. |

### Judging criteria

| Criterion | Points |
| --- | --- |
| 1. Live run on judges' inputs | 20 |
| 2. Measured accuracy | 15 |
| 3. Trust and safety | 15 |
| 4. TrueForge depth | 20 |
| 5. Real problem and usefulness | 10 |
| 6. Cost and efficiency | 10 |
| 7. Presentation and Q&A | 10 |
| Bonus: contribution to TrueForge | up to +5 |

- A team that falls between two score levels gets the lower one.
- **Only what is shown counts.** Judges score the live demo, the TrueForge
  session and the repo at the freeze. A claim in the slides or brief that is not
  shown counts as not there, so never write a claim the demo or repo cannot
  back.
- Ties are broken by the live run score, then measured accuracy, then trust and
  safety. Put work on those first.
- Go narrow and deep. One job done reliably beats ten done roughly.
