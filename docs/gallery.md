# Receipt gallery: third-party public work

Real receipts from real repositories that were not made for bylines.
Each entry below was produced by cloning a public repo that commits
its own agent session transcripts, then running `bylines verify`
against it exactly as a reviewer would. Verdicts are reported as they
came out — including FAIL. A gallery of only passes would prove
nothing.

No transcript content is reproduced here: only links, commands, and
the numbers from the reports. Re-run any entry yourself to get the
same verdict.

## 1. emir404/gartnerei-stein — partial capture, caught

- Repo: https://github.com/emir404/gartnerei-stein
  (commit `a135102bd127ad6545f5a0664eca91c9870abfbe`)
- Why this one: the repo deliberately commits its build sessions —
  `sessions/README.md` documents a `Stop` hook that snapshots the
  complete Claude Code transcript after each turn.
- Run (2026-12-25, bylines 1.1.0):

```
git clone https://github.com/emir404/gartnerei-stein
bylines verify --repo ./gartnerei-stein \
  --sessions ./gartnerei-stein/sessions \
  --harness claude-code --no-anchor
```

- Result: **FAIL — authored 2.5%**
  - 2 session files, 165 events, 2026-06-27 15:32–15:55 UTC
    (a single 23-minute window)
  - `reproduces`: fail (authored 2.5%, unwritten 97.5%)
  - `revised`: fail (0 files revised)
  - `coverage`: fail (87 unexplained files)
  - One file replayed exactly: `wikis/gaertnerei-stein-de.md`
    (140 lines: 80 authored, 60 external, replay `exact`, 1 op)
- Reading: the committed transcripts cover a setup/wiki session, not
  the site build itself — the `src/` components have no write ops in
  the supplied sessions. The receipt says exactly that, instead of
  letting "transcripts are committed" imply "the work is attested".
  With a reviewer policy counting only `src/**` and top-level
  Markdown, the verdict is still FAIL (authored 3.7%, 40 unexplained
  files). This is the failure mode bylines exists to make visible:
  partial capture, honestly labelled.

## 2. adrianad/learn — transcripts as the artifact

- Repo: https://github.com/adrianad/learn
  (commit `20c8d8f25c041765e8175fab6ff0aad52d45797c`)
- Why this one: a learning repo that syncs Claude Code transcripts
  between machines via hooks — 17 session files committed under
  `sessions/`, subagent transcripts included.
- Run (2026-12-25, bylines 1.1.0):

```
git clone https://github.com/adrianad/learn
bylines verify --repo ./learn \
  --sessions ./learn/sessions \
  --harness claude-code --no-anchor
```

- Result: **FAIL — authored 2.7%**
  - 17 session files, 1,705 events,
    2026-10-12 .. 2026-12-24
  - `reproduces`: fail (authored 2.7%, unwritten 97.3%)
  - `revised`: fail (0 files revised)
  - `coverage`: fail (73 unexplained files)
- Reading: most of this repo *is* transcript files, which no session
  "authored" line-by-line in the write/edit sense — they are harness
  output. A FAIL here is the correct, boring answer, and a useful
  calibration point: committing transcripts is not the same as
  attesting the artifact, and bylines does not confuse the two.

## Limits of this gallery

- These repos were found by searching public GitHub for committed
  Claude Code transcripts (`parentUuid` + `sessionId` in `.jsonl`
  files); they are a convenience sample, not a survey.
- Neither repo claims bylines attestation, and neither FAIL implies
  anything about the authors' honesty — only that the committed
  transcripts do not reproduce the committed artifact. That is the
  one question bylines answers.
- Want your repo here with a PASS? Commit a redacted bundle
  (`bylines redact`) next to the code and open an issue with the
  verification command. Entries are added only with a re-runnable
  command and the verdict as measured.
