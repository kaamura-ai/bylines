# bylines

[![CI](https://github.com/kaamura-ai/bylines/actions/workflows/ci.yml/badge.svg)](https://github.com/kaamura-ai/bylines/actions)
[![PyPI](https://img.shields.io/pypi/v/bylines.svg)](https://pypi.org/project/bylines/)
[![Downloads](https://img.shields.io/pypi/dm/bylines.svg)](https://pypi.org/project/bylines/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Listed in Awesome Agent Skills](https://sagargupta.online/awesome-skills/badge.svg)](https://github.com/Sagargupta16/awesome-skills)

**A receipt for agent work.**

![bylines verifying a Claude Code session](docs/demo.gif)

An AI agent did the work. Can it prove it? `bylines` replays the agent's
session transcripts, reconstructs the repository exactly as the session
built it, and classifies **every line by first appearance** — so honest
agent work comes with a receipt the author can hand over, and anyone can
check. Not a policing tool: a piece of paper that makes agent labour
legible, and tradeable.

## Try it in 60 seconds

No repo, no transcript, no setup — a synthetic session, verified live,
then caught smuggling a file it never wrote:

```
pipx run bylines demo
```

```
1) The honest repo:
   bylines: verified — authored 100.0%, revised x1

2) Now someone slips in a file the session never wrote:
   bylines: FAILED — authored 83.3%, revised x1
     secret.py: unexplained (3/6 lines authored, replay: none)
```

## For authors: prove your work

You steered an agent through a real session — hours of iteration, not a
one-prompt paste. From the outside, the two look identical. bylines lets
you attach the proof:

```
# 1. Verify your own work before you hand it over
bylines verify --repo ./myrepo --sessions ~/.claude/projects/-myrepo \
  --harness claude-code --policy policy.toml \
  --out report.json --md report.md

# 2. Redact the transcripts into a shareable bundle
#    (prompts and tool outputs removed; the verdict survives)
bylines redact --sessions ~/.claude/projects/-myrepo \
  --harness claude-code --anchor myrepo --out ./attestation

# 3. The bundle is hash-chained at redaction time, so nobody can edit
#    it afterwards without breaking verification (see below)

# 4. Render the badge and paste the snippet into your PR or README
bylines badge --report report.json --out badge.svg
```

Commit `attestation/` and `badge.svg` next to the code. A reviewer can
re-run the verification and get the same verdict — deterministically,
offline, with no account and no trust in you required.

## What bylines does not prove

Read this before you rely on a verdict, in either direction.

`bylines` proves **internal consistency**: these transcripts reproduce
this artifact under these rules. It does **not** prove:

- that the transcripts are authentic — a determined forger can fabricate
  a transcript; bylines makes forgery *costly*, not impossible;
- that a human was present, or supervised anything;
- that the timestamps are true — they are self-reported clocks.

The hash chain proves a bundle is unchanged *since redaction*. It does
not prove the redaction itself was honest: a forger can redact a
doctored transcript and chain that. The full threat model is in
`DESIGN.md`. bylines' position: raise the cost of faking from zero to
substantial, and make honest work readable. That is all, and it is
enough to be useful.

## How bylines differs

Other tools attest agent work too. The difference is where the evidence
comes from:

- **Recorder-based tools** (e.g. Chainloop, CodeStamp) capture the
  session as it happens, through their own hooks or recorder. That gives
  them signed evidence from the moment of the work — but the recorder
  has to be installed *before* the session starts, and the evidence is
  whatever their recorder saw.
- **In-session checkers** (e.g. Fairmark Verify) run inside one harness
  and check the agent's claims as the session ends. Useful, and limited
  to that harness and that moment.
- **Viewers** (e.g. agentplay) make transcripts readable but issue no
  verdict.

`bylines` works **after the fact**, on the transcripts the harnesses
already wrote — Claude Code, Codex, Gemini CLI, Antigravity and Grok
Build, plus Muse. Nothing to install into the session, and work
that is already done can still be verified. It reconstructs the
repository from the transcript, classifies every line by first
appearance, and emits a deterministic pass/fail verdict that anyone can
re-run offline — including as a GitHub Action comment on the pull
request itself.

The trade-off is the one stated above: a recorder present during the
session can sign evidence a post-hoc replay cannot. bylines raises the
cost of faking instead — and needs no one's permission, or foresight,
to check work that already happened.

## For reviewers: check a receipt

Given a repository and its transcripts (raw, or a redacted bundle),
`bylines`:

1. **Replays** every `write`/`edit` tool call in timestamp order,
   reconstructing each file exactly as the session built it.
2. **Classifies every line by first appearance.** A line counts as
   *agent-authored* only if its first appearance in the transcript is
   inside a `write`/`edit` payload. Lines that first surfaced in a tool
   result, a file read, a shell output, or a pasted blob stay *external*
   forever — later edits cannot launder them into authored lines.
3. **Checks the rules** a reviewer actually cares about:
   - `reproduces` — enough of the final code was agent-authored, little
     enough came from nowhere;
   - `in_window` — the work happened inside the allowed time window;
   - `revised` — files reached their final content through real
     iteration, not a single paste;
   - `coverage` — every file in the repo is accounted for: authored,
     declared (vendored / binary / generated, with hashes), or flagged
     unexplained;
   - `chain` — a redacted bundle's hash chain is intact: no record was
     edited, deleted, inserted, or reordered after redaction.
4. **Emits a deterministic report** (`report.json` + a human-readable
   Markdown summary). Same inputs, same verdict — re-run it yourself.

Exit code: `0` pass, `1` fail, `2` input error.

## Install

```
pipx install bylines
```

(or `pip install bylines`.)

Python 3.11+, standard library only. No network, no API keys, fully
offline.

## Quickstart

```
bylines verify \
  --repo ./my-entry \
  --sessions ./bundle/sessions \
  --harness claude-code \
  --policy policy.toml \
  --out report.json --md report.md
```

`--harness` selects the transcript format: `muse` (Muse session JSONL,
the default), `claude-code` (`~/.claude/projects/**/*.jsonl`, subagent
transcripts included), `codex` (`~/.codex/sessions/**/rollout-*.jsonl`,
including `apply_patch` writes), `gemini` (Gemini CLI
`~/.gemini/tmp/**/chats/session-*.jsonl`), `grok` (Grok Build
`~/.grok/sessions/**/updates.jsonl`), `antigravity` (Antigravity CLI
`~/.gemini/antigravity-cli/brain/**/.system_generated/logs/transcript_full.jsonl`),
or `events` (redacted bylines bundles, below). The `grok`
adapter was validated against live Grok Build 1.0.92 sessions
on 2026-12-04 for both of its writing tools — `search_replace`
(including file creation through an empty `old_string`) and
`write` (see the adapter docstring). The
`gemini` adapter is unvalidated and
ships as provisional in v1.0: Google retired Gemini CLI for
individual accounts on 2026-06-18, so a live session can now only
be produced under an enterprise Code Assist licence or a paid
API key, neither of which this project uses. The `antigravity` adapter was validated
against live Antigravity CLI 1.5.20 sessions on 2026-12-04 and
2026-12-05 for its `write_file` / `edit_file` shapes — the CLI
agent's complete writing toolset: asked in a live session to use
the line-range `replace_file_content` tool, the agent declined
and reported it is not in its toolset (the name survives in the
binary's embedded guide, presumably for the IDE surface). The
adapter handles that shape defensively, for transcripts
produced by other Antigravity surfaces.

## Redacted bundles and hash chains

Raw transcripts contain your prompts and everything your tools printed —
not something you publish. `bylines redact` converts them into a
shareable bylines event file:

```
bylines redact --sessions ~/.claude/projects/-home-dev-myrepo \
  --harness claude-code --anchor myrepo --out ./attestation
bylines verify --repo ./myrepo --sessions ./attestation --harness events
```

Redaction keeps timestamps, tool-call structure and the `write`/`edit`
payloads (those lines are the artifact itself — the repo already
publishes them), and removes all conversation text and tool outputs.
Outputs survive only as per-line SHA-256 hashes, which is exactly what
verification needs: a line first sighted in an output is still
classified *external*, so a pasted file still fails — the verdict on a
redacted bundle is the verdict on the raw transcript.

`bylines redact` also writes a `<stem>.chain.json` sidecar: every record
is hashed together with the hash of the record before it, so any edit,
deletion, insertion or reorder in the bundle breaks the chain.
`bylines verify --harness events` recomputes the chain and fails the
`chain` check on any mismatch, naming the first broken record. Bundles
made before v0.4 have no sidecar and still verify (the chain check
reports `warn`); run `bylines chain --sessions ./attestation` to anchor
them after the fact.

The chain alone has a hole: a forger can edit the bundle and re-chain
it, and the new chain is self-consistent. `bylines anchor --sessions
./attestation` closes it by writing a `<stem>.anchor.json` record
carrying the chain head. Publish that record outside the bundle —
commit it into the attested repo, paste it in a PR comment, or a gist —
and `bylines verify --harness events` checks the bundle against it
(`--anchor-file` points at a copy kept elsewhere). A re-created bundle
fails the `anchor` check even though its own chain is intact. An
anchor proves the bundle existed with that head when the anchor was
published; it does not prove the redaction itself was honest.

## The badge

`bylines badge --report report.json --out badge.svg` renders a static,
self-contained SVG badge — verdict and authored percentage — and prints
the Markdown snippet to paste next to it:

```
![bylines: verified · authored 77.4%](badge.svg)
```

No badge service, no tracking pixel, no network: the SVG is generated
locally from your report and lives in your repo like any other file.

## Receipt gallery: third-party public work

Not just our own demo: [docs/gallery.md](docs/gallery.md) holds real
receipts from public repositories that commit their own agent
transcripts, verified exactly as a reviewer would — verdicts as
measured, FAILs included. One repo's committed sessions cover only a
23-minute setup window, and the receipt says so (authored 2.5%)
instead of letting "transcripts are committed" imply attestation.

## GitHub Action

Commit a redacted bundle with your repo and verify it in CI. Minimal
workflow (`.github/workflows/bylines.yml`):

```yaml
name: bylines verify
on: [pull_request]
permissions:
  pull-requests: write   # for the verdict comment
jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: kaamura-ai/bylines@v1.1.0
        with:
          sessions: ./attestation
          harness: events
          policy: ./policy.toml
```

See [`examples/pr-comment/`](examples/pr-comment/) for a complete,
self-contained fixture (sample code, redacted bundle, policy) that
this repository's own workflow runs on every pull request — including
[PR #1](https://github.com/kaamura-ai/bylines/pull/1), where the
action posted its verdict comment on its own dogfood PR.

The action fails the job on a `fail` verdict and uploads `report.json` /
`report.md` as artifacts.

On `pull_request` events it also posts the verdict summary as a PR
comment (updated in place on re-runs, not spammed). That requires the
workflow token to be allowed to comment:

```yaml
permissions:
  pull-requests: write
```

Set `comment: "false"` in the action inputs to disable the comment.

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

v1.1.0 — transcript adapters for Muse, Claude Code, Codex, Gemini CLI
(provisional — see the harness note above), Antigravity and Grok Build,
the replay engine, the checks (reproduces / in_window / revised /
coverage / chain, plus anchor for redacted bundles), JSON/Markdown
reports, redacted bundles (`bylines redact`) with hash-chain anchoring,
a verified badge (`bylines badge`), and a GitHub Action that can join
the PR conversation (see `DESIGN.md`, `ROADMAP.md`). Published on PyPI
and as "bylines verify" on the GitHub Marketplace; listed in
[awesome-ai-coding-tools](https://github.com/launchapp-dev/awesome-ai-coding-tools)
and [awesome-skills](https://github.com/Sagargupta16/awesome-skills).

Validated against a production corpus: a real contest submission
verified by a platform's own (closed) checker reproduces the same
verdict under bylines, from both the raw and the redacted transcript.

See `examples/self-verification/` for bylines verifying its own
development session — bundle, policy and report included, warts and all.
The maintainer's own agent also runs bylines as a registered skill, so the
receipt gets dogfooded on real work, not just in tests.

## Support

bylines is a one-maintainer project. If it proves useful, the most
helpful thing you can do is [star the repository](https://github.com/kaamura-ai/bylines)
so other maintainers can find it — or open an issue when a verdict
looks wrong. A wrong verdict is this project's most valuable bug
report.

## Writing

- [bylines 1.0: a receipt for agent work, now across all five majors](https://dev.to/kaamuraai/bylines-10-a-receipt-for-agent-work-now-across-all-five-majors-3j38)
- [My tests all passed. The first real Grok session failed.](https://dev.to/kaamuraai/my-tests-all-passed-the-first-real-grok-session-failed-1bg2)
- [How to verify what your AI coding agent actually did — by replaying its session transcript](https://dev.to/kaamuraai/how-to-verify-what-your-ai-coding-agent-actually-did-by-replaying-its-session-transcript-1lb4)

## License

MIT
