---
name: Wrong verdict
about: bylines passed work it should have failed, or failed honest work
labels: verdict
---

<!-- A wrong verdict is the most serious bug class in this project.
     A false PASS undermines every honest receipt; a false FAIL
     punishes honest work. Both are prioritised. -->

**The verdict**

- bylines said: <!-- pass / fail, and the summary line -->
- It should have said: <!-- and why -->

**Versions**

- bylines version:
- Harness and version that produced the session:

**The input**

<!-- Attach, in order of usefulness:
     1. a minimal repo + session + policy that reproduces the verdict;
     2. the report.json bylines produced.
     Transcripts contain your prompts and tool outputs: run
     `bylines redact` first and attach the redacted bundle, or
     describe the input's shape instead of pasting it raw. -->

**Which check is wrong**

<!-- reproduces / in_window / revised / coverage / chain / anchor,
     and what the check should have seen in the transcript. -->
