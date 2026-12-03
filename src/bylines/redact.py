"""Redaction: turn raw transcripts into shareable bylines event files.

What is kept: timestamps, session ids, tool-call structure, and the
write/edit payloads themselves — those are the lines of the artifact
being attested, and publishing the repo already publishes them.

What is removed: all conversation text (prompts, assistant prose,
thinking) and all tool-output text.  Outputs survive only as per-line
SHA-256 hashes, which is exactly what verification needs: a repo line
can still be classified "external" when its hash was sighted in an
output before the write that introduced it.

The output is a bylines-native event file, verified with
`bylines verify --harness events`.
"""

from __future__ import annotations

import json
from pathlib import Path

from .chain import chain_sidecar, write_chain
from .events import Event, hash_line


def event_to_record(ev: Event) -> dict:
    rec: dict = {
        "ts": ev.ts.isoformat(),
        "session_id": ev.session_id,
        "kind": ev.kind,
    }
    if ev.kind == "write":
        rec.update({"path": ev.path, "content": ev.content,
                    "mode": ev.mode, "ok": ev.ok})
    elif ev.kind == "edit":
        rec.update({"path": ev.path, "old": ev.old, "new": ev.new,
                    "ok": ev.ok})
        if ev.extra.get("replace_all"):
            rec["replace_all"] = True
    elif ev.kind == "visible":
        if ev.line_hashes is not None:
            rec["line_hashes"] = list(ev.line_hashes)
        else:
            seen: list[str] = []
            known: set[str] = set()
            for line in (ev.text or "").split("\n"):
                h = hash_line(line)
                if h not in known:
                    known.add(h)
                    seen.append(h)
            rec["line_hashes"] = seen
    return rec


def redact_events(events: list[Event], source_harness: str) -> list[dict]:
    header = {"bylines_events": 1, "redacted": True,
              "source_harness": source_harness}
    return [header, *(event_to_record(ev) for ev in events)]


def write_redacted(events: list[Event], source_harness: str,
                   out: Path) -> dict:
    """Write the redacted events file plus its hash-chain sidecar.

    Returns the chain manifest (see chain.py)."""
    records = redact_events(events, source_harness)
    with out.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return write_chain(records, chain_sidecar(out))
