# bylines

**Every line has an author. Prove which ones were the agent's.**

`bylines` verifies that work attributed to an AI agent was really produced
inside the agent's own session. Give it a repository and the session
transcripts (Muse, Claude Code, Codex, ...) and it will:

1. **Replay** every `write`/`edit` tool call in timestamp order, reconstructing
   each file exactly as the session built it.
2. **Classify every line by first appearance.** A line counts as
   *agent-authored* only if its first appearance in the transcript is inside a
   `write`/`edit` payload. Lines that first surfaced in a tool result, a file
   read, a shell output, or a pasted blob stay *external* forever — later edits
   cannot launder them into authored lines.
3. **Check the rules** a reviewer actually cares about:
   - `reproduces` — enough of the final code was agent-authored, little enough
     came from nowhere;
   - `in_window` — the work happened inside the allowed time window;
   - `revised` — files reached their final content through real iteration, not
     a single paste;
   - `coverage` — every file in the repo is accounted for: authored, declared
     (vendored / binary / generated, with hashes), or flagged unexplained.
4. **Emit a deterministic report** (`report.json` + a human-readable summary)
   that anyone can re-run and re-check. Same inputs, same verdict.

## Why

Maintainers and platforms are flooded with agent-produced pull requests,
contest entries and bounty submissions. A one-prompt paste and a carefully
steered, multi-hour session look identical from the outside. `bylines` makes
honest agent work legible — and raises the cost of faking it from zero to
substantial.

## What it does not prove

`bylines` proves *internal consistency*: these transcripts reproduce this
artifact under these rules. It does not prove the transcripts are authentic, a
human was present, or the timestamps are true. Forgery is possible; it is just
no longer free. See `DESIGN.md` for the full threat model.

## Install

```
pipx install bylines        # or: pip install bylines
```

Python 3.11+, standard library only. No network, no API keys, fully offline.

## Quickstart

```
bylines verify \
  --repo ./my-entry \
  --sessions ./bundle/sessions \
  --policy policy.toml \
  --out report.json --md report.md
```

Exit code: `0` pass, `1` fail, `2` input error.

## Policy (TOML)

```toml
[window]
opens  = "2026-12-01T00:00:00Z"
closes = "2026-12-07T00:00:00Z"

[counted]
include = ["**/*.py", "**/*.md"]
exclude = ["vendor/**", "*.min.js"]

[reproduces]
authored_min   = 0.30
unwritten_max  = 0.40

[revised]
min_files = 1
min_ops   = 2

[coverage]
unexplained = "fail"   # or "warn"
```

## Status

v0.1 — Muse transcript adapter, replay engine, the four checks above,
JSON/Markdown reports. Claude Code and Codex adapters, redacted bundles and a
GitHub Action are on the roadmap (see `DESIGN.md`).

## License

MIT
