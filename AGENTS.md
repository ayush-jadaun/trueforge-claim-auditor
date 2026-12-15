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
