"""Normalized event schema shared by all harness adapters.

An adapter turns one transcript file into a list of Events.  Everything
downstream (replay, checks) only ever sees Events, never raw transcripts.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

_TS_FRACTION = re.compile(r"(\.\d{6})\d+")


def hash_line(line: str) -> str:
    """Stable per-line hash; redacted bundles sight lines by hash only."""
    return hashlib.sha256(line.encode("utf-8")).hexdigest()


def parse_ts(value: str) -> datetime:
    """Parse an ISO-8601 timestamp, tolerating nanosecond fractions."""
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    text = _TS_FRACTION.sub(r"\1", text)
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class Event:
    """One normalized transcript event.

    kind:
      "write"   - a write/create tool call carrying full file content
      "edit"    - an edit tool call carrying old_text -> new_text
      "visible" - text that became visible to the agent without authoring
                  anything (tool outputs, file reads, shell args/output,
                  messages).  Lines first seen here are external forever.
      "meta"    - anything else timestamped (used by the window check)
    """

    ts: datetime
    session_id: str
    kind: str
    path: str | None = None          # repo-relative path for write/edit
    content: str | None = None       # write payload
    mode: str = "overwrite"          # write mode: overwrite | append
    old: str | None = None           # edit old_text
    new: str | None = None           # edit new_text
    text: str | None = None          # visible text blob
    ok: bool = True                  # tool call succeeded (for write/edit)
    line_hashes: tuple[str, ...] | None = None  # redacted visible sighting
    extra: dict = field(default_factory=dict)

    def visible_texts(self) -> list[tuple[str, str]]:
        """(classification, text) pairs this event makes visible, in order.

        classification is "authored" for write/edit payloads and "external"
        for everything else.
        """
        if self.kind == "write" and self.content is not None:
            return [("authored", self.content)]
        if self.kind == "edit" and self.new is not None:
            return [("authored", self.new)]
        if self.kind == "visible" and self.text:
            return [("external", self.text)]
        return []
