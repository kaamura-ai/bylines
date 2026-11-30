# bylines verification report

**Verdict: PASS**

`bylines: verified — authored 77.4%, in-window, revised x8`

- Repo: `/home/hatch/workspace/selfcheck/bylines`
- Sessions: 1 file(s), 476 events, 2026-11-30T14:31:21.428591+00:00 .. 2026-11-30T16:56:34.806773+00:00
- Harness: events

## Checks

| check | status | detail |
|---|---|---|
| reproduces | pass | authored 77.4% (min 30.0%), unwritten 22.6% (max 40.0%) |
| in_window | pass | 0 violation(s) / 476 events |
| revised | pass | 8 file(s) revised |
| coverage | warn | 2 unexplained file(s) |

## Files (counted)

| file | lines | authored | external | unknown | replay | ops |
|---|---:|---:|---:|---:|---|---:|
| src/bylines/cli.py | 248 | 214 | 34 | 0 | exact | 8 |
| src/bylines/checks.py | 160 | 138 | 18 | 4 | diverged | 3 |
| src/bylines/adapters/claude_code.py | 156 | 139 | 17 | 0 | exact | 1 |
| README.md | 145 | 109 | 36 | 0 | exact | 6 |
| DESIGN.md | 140 | 11 | 63 | 66 | none | 0 |
| src/bylines/adapters/muse.py | 136 | 117 | 19 | 0 | exact | 2 |
| tests/test_redact.py | 135 | 109 | 26 | 0 | exact | 3 |
| tests/test_claude_code.py | 125 | 102 | 23 | 0 | exact | 1 |
| src/bylines/replay.py | 120 | 96 | 18 | 6 | diverged | 5 |
| tests/test_cli.py | 103 | 82 | 21 | 0 | exact | 2 |
| src/bylines/report.py | 85 | 77 | 8 | 0 | exact | 1 |
| tests/test_replay.py | 76 | 54 | 18 | 4 | diverged | 1 |
| src/bylines/policy.py | 75 | 67 | 8 | 0 | exact | 1 |
| src/bylines/events.py | 73 | 58 | 15 | 0 | exact | 3 |
| src/bylines/redact.py | 64 | 51 | 13 | 0 | exact | 1 |
| src/bylines/adapters/eventfile.py | 47 | 40 | 7 | 0 | exact | 1 |
| src/bylines/adapters/__init__.py | 12 | 8 | 4 | 0 | exact | 2 |
| src/bylines/__init__.py | 4 | 2 | 2 | 0 | exact | 2 |

## What this proves — and what it does not

This report proves internal consistency: the supplied transcripts reproduce the supplied artifact under the supplied policy, and anyone can re-run the verification to get the same verdict. It does not prove the transcripts are authentic, that a human was present, or that timestamps are true. Forgery is possible — it is just no longer free.
