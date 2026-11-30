# Self-verification: bylines verifies its own development

This directory is a complete, runnable example — and the artifact under
examination is **bylines itself**.

bylines v0.1–v0.2 was written by an AI agent (Muse) in a single long
session on 2026-11-30. Afterwards, the session transcript was redacted
with bylines' own `redact` command and verified with bylines itself:

```
bylines redact --sessions <the session> --harness muse \
    --anchor bylines --path-prefix "~/workspace/bylines" --out bundle/
bylines verify --repo bylines --sessions bundle/ \
    --harness events --policy policy.toml
```

The `--path-prefix` matters: the session also touched other projects,
and their write/edit payloads are *not* in this bundle — only bylines'
own. Conversation text and tool outputs were stripped by redaction;
outputs survive only as per-line SHA-256 hashes.

## The verdict (report.md / report.json, unedited)

**PASS — authored 77.4%, in-window, revised ×8, coverage: warn.**

Reproduce it from the parent directory of a clone of this repo:

```
bylines verify --repo bylines \
    --sessions bylines/examples/self-verification/bundle \
    --harness events \
    --policy bylines/examples/self-verification/policy.toml
```

You should get the identical verdict — that determinism is the point.

## What the checker caught (the interesting part)

A clean 100% would be suspicious. The report is honest about three
things, and all three are true:

- **DESIGN.md is not credited** (11 of 140 lines authored, coverage:
  unexplained). It began as a copy of a design note from a predecessor
  project, moved into place with a shell `cp` — so this session never
  wrote it through a writing tool, and bylines refuses to count it.
- **Three files diverge in replay** (`checks.py`, `replay.py`,
  `tests/test_replay.py`, each with a handful of unattributed lines).
  During a bug fix, a few lines were patched through a shell heredoc
  instead of the write/edit tools. Lines that never pass through the
  agent's own writing calls are not "authored" — the same rule
  transcript-checked platforms enforce, and the reason this example
  exists.
- **`.gitignore` is unexplained** for the same reason: its one change
  was an `echo >>` in a shell command.

Everything else — all of `src/`, the tests, the main README — replays
exactly, most of it through several revisions (cli.py: 8 write
operations).

## Files

- `bundle/` — the redacted event file (476 events, one session).
- `policy.toml` — the policy the verification ran under.
- `report.json`, `report.md` — the generated reports, byte-for-byte as
  the tool emitted them.
