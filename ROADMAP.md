# bylines roadmap — the "done for now" form is v1.0

Positioning: **a receipt for agent work.** bylines exists so that honest
agent work can be *proved* by the people (and agents) who did it, and
*checked* by the people who receive it. Not a policing tool: a piece of
paper that makes agent labour tradeable.

## v1.0 definition of done

### Proof side (the author's experience)
- [x] `bylines redact` — shareable bundles that keep the verdict
- [x] Hash-chain anchoring of bundles (v0.4)
- [x] External anchoring: the chain head can be pinned outside the
      bundle (a git commit, a public timestamp), so a bundle cannot be
      quietly re-created later (`bylines anchor`, 2026-12-03)
- [x] A "verified by bylines" badge/snippet generated from a report —
      something the author *wants* to attach to a PR or submission (v0.5)

### Checking side (the receiver's experience)
- [x] Replay engine + reproduces / in_window / revised / coverage checks
- [x] `chain` check (v0.4)
- [x] JSON + Markdown reports, deterministic verdicts
- [x] GitHub Action (gate + report artifacts), on the Marketplace
- [x] The Action can post its verdict as a PR comment, joining the
      review conversation instead of only failing the job (v0.5)

### Coverage — the five majors' agents
The coverage rule: every major vendor's coding agent gets a
first-class adapter, maintained to the same standard. Depth per
harness over breadth of logo-collecting — a verdict is only worth
what the adapter faithfully captures.

- [x] OpenAI — Codex
- [x] Anthropic — Claude Code
- [x] Meta — Muse
- [x] Google — Gemini CLI / Antigravity (adapters built; Antigravity
  live-validated 2026-12-04; Gemini ships provisional in v1.0 —
  Google retired the individual Gemini CLI client on 2026-06-18, so
  live capture requires an enterprise licence or a paid API key)
- [x] xAI — Grok Build (adapter built; live-validated 2026-12-04
  for the search_replace shapes, including creation via an empty
  old_string; the write tool's live shape remains unobserved)
- Any other harness can still be verified through the redacted
  `events` format; native adapters follow demand and format
  stability.

### Trust surface
- [x] README leads with the proof story ("receipt"), with the threat
      model — what bylines does *not* prove — in plain sight (v0.5)
- [x] CONTRIBUTING.md, SECURITY.md, CHANGELOG.md (v0.5)

### Distribution (done)
- [x] PyPI (`pipx install bylines`), GitHub Releases, Marketplace listing

## Explicitly out of scope for 1.0
- No hosted service / SaaS, no web UI
- bylines never becomes a signing authority; anchoring uses external,
  public witnesses
- No adapter sprawl beyond the majors without a concrete user need:
  each adapter is a standing promise to track that harness's format
  drift, and a shallow adapter that misjudges is worse than none

## Release plan
- **v0.5** — proof-side polish: README reframing, PR-comment Action,
  verified badge, CONTRIBUTING / SECURITY / CHANGELOG
- **v1.0** — external anchoring + the remaining majors (Google,
  xAI); 1.0.0 ships to PyPI, GitHub Releases and the Marketplace.
  After 1.0 the project is in maintenance: fixes, adapter updates,
  and responding to users.
