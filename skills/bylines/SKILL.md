---
name: bylines
description: A receipt for agent work. Verify that code in a repo or PR was genuinely produced in an AI agent's session by replaying the session transcript and classifying every line by first appearance. Use when handing over agent-written work, reviewing an agent's PR, or attaching proof of authorship. Supports Claude Code, Codex, Muse, Grok Build, Antigravity and Gemini CLI (provisional) transcripts; redacted bundles share the verdict without sharing prompts.
---

# bylines — a receipt for agent work

An AI agent did the work. Can it prove it? `bylines` replays the agent's
session transcripts, reconstructs the repository exactly as the session
built it, and classifies **every line by first appearance** — authored in
session, seen from outside, or unexplained. Honest agent work comes with
a receipt the author can hand over and anyone can check.

## Install

```
pipx install bylines        # or: pip install bylines
bylines demo                # 60-second zero-setup demo
```

## Verify your own work before handing it over

```
bylines verify --repo ./myrepo \
    --sessions ~/.claude/projects/-myrepo \
    --harness claude-code \
    --out report.json --md report.md
```

Harnesses: `claude-code`, `codex`, `muse`, `grok`, `antigravity`,
`gemini` (provisional), `events` (redacted bundles).

The report gives a verdict plus per-check results: reproduces (authored
share), in-window, revised (iteration evidence), coverage (unexplained
files), chain/anchor for bundles.

## Share the proof without sharing the prompts

```
# Redact transcripts into a shareable, hash-chained bundle
bylines redact --sessions ~/.claude/projects/-myrepo \
    --harness claude-code --anchor myrepo --out ./attestation

# Anyone can re-verify from the bundle alone
bylines verify --repo ./myrepo --sessions ./attestation --harness events

# Render a badge for the PR or README
bylines badge --report report.json --out badge.svg
```

## Reading a verdict honestly

- A clean 100% is not required and can look suspicious. Real sessions
  have shell-heredoc patches and copied files; bylines refuses to credit
  lines that never passed through the agent's writing tools, and says so.
- `unexplained` files are the interesting signal: code in the repo that
  the session never wrote.
- Never claim a PASS the report did not give. Quote the badge line and
  the checks as they are.

## More

- Repo: https://github.com/kaamura-ai/bylines
- Self-verification example (bylines verifying its own development,
  warts and all): `examples/self-verification/` in the repo
- Python standard library only, no network.
