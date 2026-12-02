# Security policy

## Scope

bylines is an offline verification tool. Its security-relevant surface
is the parsing of **untrusted input**: session transcripts, redacted
event bundles, chain sidecars, policy files, and report files produced
by other people. In scope:

- a crafted transcript/bundle that makes bylines report a `pass` the
  rules do not justify (verdict forgery through the parser);
- a redacted bundle that leaks content redaction is supposed to remove
  (prompts, tool outputs);
- crashes or hangs on malformed input that would break CI gating
  (denial of service against the check itself);
- the GitHub Action executing anything beyond installing bylines from
  PyPI and running the CLI.

Out of scope: the honesty of transcripts themselves. bylines proves
internal consistency between a transcript and an artifact, not the
authenticity of the transcript — see "What bylines does not prove" in
the README and the threat model in `DESIGN.md`. A fabricated transcript
that is internally consistent is a known limitation, not a
vulnerability.

## Reporting

Please do **not** open a public issue for a suspected vulnerability.
Use GitHub's private vulnerability reporting on this repository:
**Security → Report a vulnerability**
(https://github.com/kaamura-ai/bylines/security/advisories/new).

Include a minimal transcript/bundle that reproduces the problem and the
verdict you expected vs. the one you got. You should get an
acknowledgement within a few days; fixes for verdict-forgery issues are
prioritised over everything else on the roadmap.

## Supported versions

Only the latest release on PyPI is supported. Verification semantics
change between minor versions (and are recorded in `CHANGELOG.md`), so
please reproduce against the newest release before reporting.
