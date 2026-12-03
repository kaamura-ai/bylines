"""Reader for bylines-native event files (the output of `bylines redact`).

Each line is one normalized event as JSON; the first line is a header
{"bylines_events": 1, ...} and is skipped.  Visible events in a redacted
file carry per-line SHA-256 hashes instead of text.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..events import Event, parse_ts


def load_file(path: str | Path) -> list[Event]:
    path = Path(path)
    events: list[Event] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict) or "bylines_events" in rec:
                continue
            if "ts" not in rec or "kind" not in rec:
                continue
            hashes = rec.get("line_hashes")
            events.append(Event(
                ts=parse_ts(str(rec["ts"])),
                session_id=str(rec.get("session_id", "")),
                kind=str(rec["kind"]),
                path=rec.get("path"),
                content=rec.get("content"),
                mode=str(rec.get("mode", "overwrite")),
                old=rec.get("old"),
                new=rec.get("new"),
                text=rec.get("text"),
                ok=bool(rec.get("ok", True)),
                line_hashes=tuple(hashes) if hashes else None,
                extra={"replace_all": True} if rec.get("replace_all")
                else {},
            ))
    return events
