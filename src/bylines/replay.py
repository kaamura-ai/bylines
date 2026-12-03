"""Transcript replay: reconstruct files and classify every line.

The core rule is *first appearance decides*.  Events are processed in
timestamp order; the first time a line becomes visible anywhere in the
transcript its class is fixed forever:

  - first seen inside a write/edit payload  -> "authored"
  - first seen inside a tool output         -> "external"
  - never seen                              -> "unknown"

Later edits cannot launder an external line into an authored one, because
the class was fixed when the line first surfaced.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .events import Event, hash_line


def to_relpath(raw: str, repo_name: str) -> str | None:
    """Map a session-side path to a repo-relative path, or None if outside.

    The repo root is the FIRST directory named after the repo: a path
    like ~/workspace/bylines/src/bylines/cli.py maps to
    src/bylines/cli.py, not cli.py (the last occurrence would strip the
    repo's own nested directory of the same name).
    """
    p = raw.replace("\\", "/")
    if repo_name:
        marker = f"/{repo_name}/"
        idx = p.find(marker)
        if idx >= 0:
            return p[idx + len(marker):]
        if p.startswith(f"{repo_name}/"):
            return p[len(repo_name) + 1:]
    if p.startswith(("/", "~")):
        return None
    if p.startswith("./"):
        p = p[2:]
    return p or None


@dataclass
class ReplayResult:
    first_seen: dict[str, str] = field(default_factory=dict)
    first_seen_hash: dict[str, str] = field(default_factory=dict)
    states: dict[str, str] = field(default_factory=dict)
    ops: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    event_count: int = 0
    ts_min: datetime | None = None
    ts_max: datetime | None = None

    def classify(self, line: str) -> str:
        cls = self.first_seen.get(line)
        if cls is not None:
            return cls
        return self.first_seen_hash.get(hash_line(line), "unknown")


def replay(events: list[Event], repo_name: str) -> ReplayResult:
    result = ReplayResult()
    ordered = sorted(events, key=lambda e: e.ts)
    result.event_count = len(ordered)
    if ordered:
        result.ts_min = ordered[0].ts
        result.ts_max = ordered[-1].ts

    for ev in ordered:
        # 1. Sight lines (first appearance fixes the class).  Redacted
        # visible events carry per-line hashes instead of text; write/edit
        # payloads are never redacted, so hash sightings are always
        # "external".  The text and hash maps are consulted together so a
        # hash sighting that came first beats a later text sighting.
        for cls, text in ev.visible_texts():
            for line in text.split("\n"):
                if line in result.first_seen:
                    continue
                h = hash_line(line)
                earlier = result.first_seen_hash.get(h)
                if earlier is not None:
                    result.first_seen[line] = earlier
                    continue
                result.first_seen[line] = cls
                result.first_seen_hash[h] = cls
        if ev.line_hashes:
            for h in ev.line_hashes:
                if h not in result.first_seen_hash:
                    result.first_seen_hash[h] = "external"

        # 2. Apply file mutations from successful write/edit calls.
        if ev.kind not in ("write", "edit") or not ev.ok or not ev.path:
            continue
        rel = to_relpath(ev.path, repo_name)
        if rel is None:
            continue
        if ev.kind == "write":
            if ev.mode == "append":
                result.states[rel] = result.states.get(rel, "") + (ev.content or "")
            else:
                result.states[rel] = ev.content or ""
            result.ops[rel] = result.ops.get(rel, 0) + 1
        else:  # edit
            current = result.states.get(rel)
            if current is None:
                result.warnings.append(
                    f"edit to never-written file skipped: {rel}")
                continue
            if ev.old not in current:
                result.warnings.append(
                    f"edit old_text not found, skipped: {rel}")
                continue
            if ev.extra.get("replace_all"):
                result.states[rel] = current.replace(ev.old,
                                                     ev.new or "")
            else:
                result.states[rel] = current.replace(ev.old,
                                                     ev.new or "", 1)
            result.ops[rel] = result.ops.get(rel, 0) + 1

    return result
