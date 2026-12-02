# Contributing to bylines

Thanks for considering it. bylines is a small, single-purpose tool and
aims to stay that way: Python 3.11+, **standard library only**, fully
offline. Contributions that keep those properties are very welcome.

## Development setup

```
git clone https://github.com/kaamura-ai/bylines
cd bylines
python3 -m venv .venv
.venv/bin/pip install -e . pytest build twine
.venv/bin/python -m pytest
```

The whole suite (unit + end-to-end over synthetic transcripts) should
pass in well under a second. There is nothing else to run: no services,
no network, no code generation step.

## The stdlib-only rule

No third-party runtime dependencies, ever. This is a design constraint,
not an oversight:

- anyone can audit the verifier they are trusting with a verdict;
- `pipx install bylines` works everywhere Python 3.11+ does;
- the tool keeps working offline, inside CI sandboxes and contest
  harnesses alike.

Test/build tooling (pytest, build, twine) is dev-only and never imported
by the package.

## How the pieces fit

```
transcript files ── adapters ──> normalized Events ──> replay ──> checks ──> report.json / report.md
```

- `src/bylines/events.py` — the normalized `Event` schema every adapter
  emits. Downstream code only ever sees Events, never raw transcripts.
  Kinds: `write` (full content), `edit` (old → new), `visible` (text the
  agent saw without authoring: tool outputs, reads, shell text — lines
  first seen here are *external* forever), `meta` (timestamps for the
  window check).
- `src/bylines/adapters/` — one module per harness, each exposing
  `load_file(path) -> list[Event]`, registered in the `ADAPTERS` dict in
  `adapters/__init__.py`.
- `src/bylines/replay.py` — replays write/edit events in timestamp
  order and classifies every line by first appearance.
- `src/bylines/checks.py` — the policy-driven checks.
- `src/bylines/redact.py` / `chain.py` — redacted bundles and their
  hash-chain sidecars.
- `src/bylines/cli.py` — `verify` / `report` / `redact` / `chain` /
  `badge` subcommands.

## Adding an adapter

1. Study the harness's real transcript format. Cross-check against the
   harness's own source or protocol definitions where available — do
   not guess field names.
2. Map every writing channel the harness has (full writes, patches,
   shell redirection if it is a distinct channel, …). A write channel
   the adapter misses is a hole in every verdict.
3. Map what counts as `visible`: tool outputs and reads must be sighted
   so pasted content is classified external. Failed tool calls must be
   marked (`ok=False`) — a failed write authors nothing.
4. Emit `Event`s with timezone-aware UTC timestamps, register the
   adapter, and add tests with small synthetic transcripts: a genuine
   session that passes, a pasted-file session that fails, a failed-write
   case.

The coverage rule from `ROADMAP.md` applies: first-class adapters are
for the major vendors' agents (OpenAI, Anthropic, Meta, Google, xAI).
Other harnesses are served by converting to the `events` format.

## The honest-verdict principle

bylines exists to make honest work legible. That cuts both ways in this
codebase:

- **Never tune a check to make a corpus pass.** If a real transcript
  exposes a wrong verdict, fix the semantics, not the threshold.
- **Reports state their limits.** The "what this does not prove"
  wording in reports and the README is part of the product, not fine
  print. Do not weaken it.
- **Warts stay visible.** The self-verification example ships its
  imperfections (a `cp`'d file scoring as barely authored) on purpose.
  A clean 100% would be suspicious; honest numbers are the brand.
- If a change makes forgery cheaper, it needs a very good reason and a
  threat-model note in `DESIGN.md`.

## Pull requests

- Keep the diff focused; run the full test suite before pushing.
- New behaviour needs tests; changed verdict semantics need a
  `CHANGELOG.md` entry under `## [Unreleased]`.
- Commit messages in the style of the existing log: a short imperative
  subject naming the area (`adapters:`, `README:`, `v0.x.y:` …).
