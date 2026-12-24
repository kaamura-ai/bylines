# Changelog

All notable changes to bylines are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/); versions are the PyPI /
GitHub Release versions.

## [Unreleased]

### Added

- `docs/gallery.md`: receipt gallery from third-party public
  repositories that commit their own agent transcripts, verified as a
  reviewer would, FAILs included.

### Changed

- GitHub Action: default `version` input bumped to 1.1.0; README
  Action section now leads with a complete minimal workflow and links
  the `examples/pr-comment/` fixture and the PR #1 dogfood comment.

## [1.1.0] - 2026-12-22

### Added

- `bylines demo`: a 60-second zero-setup demo. Builds a synthetic repo
  and the session that supposedly wrote it, verifies the honest version
  (PASS), then slips in a file the session never wrote and shows it
  caught as unexplained.

## [1.0.0] - 2026-12-04

### Added

- Gemini CLI adapter (`--harness gemini`): reads ChatRecordingService
  JSONL sessions (`~/.gemini/tmp/**/chats/session-*.jsonl`), including
  the recorder's mutation-log semantics (per-id deduplication,
  `$set` / `$patch` / `$rewindTo`). Writing tools: `write_file` and
  `replace` (an empty `old_string` is a creation).
- Grok Build adapter (`--harness grok`): reads ACP `updates.jsonl`
  session logs (`~/.grok/sessions/**`), with the `write` /
  `search_replace` tools taken from a live session's own
  `tool_definitions.json`.
- Antigravity CLI adapter (`--harness antigravity`): reads the
  plaintext `transcript_full.jsonl` step log
  (`~/.gemini/antigravity-cli/brain/**/.system_generated/logs/`),
  ordered by `step_index`, with double-encoded tool arguments
  decoded. `write_to_file` / `write_file` carry full file content;
  `replace_file_content` edits are line-range addressed and are
  converted to edit events against the session's own tracked file
  state. The condensed `transcript.jsonl` is ignored when the full
  transcript sits next to it.
- External anchoring: `bylines anchor` writes an anchor record pinning
  a bundle's chain head outside the bundle (a file to commit or
  publish); `verify --harness events` gains an `anchor` check that
  fails when a bundle was re-created and re-chained after anchoring.

Of the new adapters, Antigravity and Grok were validated against
live sessions on 2026-12-04 (Grok for both of its writing
tools). The Gemini adapter ships
provisional: Google
retired Gemini CLI for individual accounts on 2026-06-18, so live
capture now requires an enterprise licence or a paid API key.
See the adapter docstrings for what is verified and what is not.

## [0.5.0] - 2026-12-02

Proof-side polish: bylines as the author's receipt, not just the
reviewer's gate.

### Added

- `bylines badge` subcommand: renders a self-contained static SVG badge
  (verdict + authored %) from a `report.json` and prints the Markdown
  snippet to paste next to it. No badge service, no network.
- GitHub Action: on `pull_request` events the verdict summary is posted
  as a PR comment (updated in place on re-runs), behind the new
  `comment` input (default `"true"`). Requires `pull-requests: write`
  permission for the workflow token.
- `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, and the public
  `ROADMAP.md` defining the v1.0 "done for now" form.

### Changed

- README reframed around the receipt story: the author's proof workflow
  (verify → redact → chain → badge) first, the reviewer's workflow
  second, and a prominent "What bylines does not prove" section.
- Action `version` input default is now `0.5.0`.

## [0.4.0] - 2026-12-02

### Added

- Hash-chain anchoring for redacted bundles: `bylines redact` writes a
  `<stem>.chain.json` sidecar hashing each record together with its
  predecessor; `verify --harness events` gains a fifth `chain` check
  that fails on any edit, deletion, insertion, or reorder, naming the
  first broken record.
- `bylines chain` subcommand to anchor pre-0.4 bundles after the fact.
  Legacy bundles without a sidecar still verify with `chain: warn`.

### Changed

- GitHub Action installs bylines from PyPI via a `version` input
  instead of a git ref; the harness list includes `codex`.

## [0.3.0] - 2026-12-01

### Added

- Codex adapter: rollout JSONL sessions (`~/.codex/sessions/**`),
  `apply_patch` mapped to write/edit events, patch failures detected
  from output text, `exec_command` treated as a non-writing channel
  whose outputs are sighted as external.
- PyPI package metadata (project URLs, classifiers, keywords).

## [0.2.0] - 2026-12-01

### Added

- Claude Code adapter (`~/.claude/projects/**/*.jsonl`, subagent
  transcripts included).
- Redacted bundles: `bylines redact` converts raw transcripts into
  shareable bylines event files — timestamps, tool-call structure, and
  write/edit payloads kept; conversation text removed; tool outputs
  survive only as per-line SHA-256 hashes. The verdict on a redacted
  bundle matches the verdict on the raw transcript.
- `redact --path-prefix` to scope a bundle to one project when a
  session touched several.
- GitHub Action (`kaamura-ai/bylines`) running verification in CI and
  uploading the reports as artifacts.
- `examples/self-verification/`: bylines verifying its own development
  session (PASS, authored 77.4%), bundle and report included.

## [0.1.0] - 2026-12-01

### Added

- Transcript-replay verification engine: write/edit calls replayed in
  timestamp order, every line classified by first appearance
  (agent-authored vs. external vs. unknown).
- Muse harness adapter (session JSONL).
- Policy-driven checks: `reproduces` (authored / unwritten thresholds),
  `in_window`, `revised`, `coverage`; policies in TOML.
- Deterministic `report.json` + Markdown report; exit codes 0/1/2.
