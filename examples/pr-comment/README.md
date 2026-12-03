# PR-comment dogfood fixture

A minimal, self-contained example used by
`.github/workflows/bylines-verify.yml` to exercise the bylines GitHub
Action — including its PR-comment step — on this repository's own pull
requests.

- `sample/hello.py` — a two-line program with a greeting, written and
  then revised twice in the fixture session.
- `bundle/` — the redacted bylines bundle for that session
  (`session.events.jsonl` + hash-chain sidecar + external anchor),
  produced with `bylines redact` and pinned with `bylines anchor`.
- `policy.toml` — the verification window and thresholds.

Verify it locally from the repository root:

```
bylines verify --repo examples/pr-comment/sample \
  --sessions examples/pr-comment/bundle \
  --harness events --policy examples/pr-comment/policy.toml
```

Expected: PASS — authored 100%, in-window, revised ×1, chain and
anchor pass.
