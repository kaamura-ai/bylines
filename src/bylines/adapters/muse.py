"""Muse session transcript adapter.

Muse session files are JSONL.  Each line is a record:

    {"type": "session_header", "session_id": ..., "created_at": ...}
    {"type": "item", "created_at": ..., "seq": n, "item": {...}}
    {"type": "compaction_checkpoint", "created_at": ..., ...}

Item shapes that matter:

    {"type": "function_call", "name": "write", "call_id": ...,
     "arguments": "<json string>"}        # write: {path, content, mode?}
                                          # edit:  {path, old_text, new_text}
    {"type": "function_call_output", "call_id": ..., "output": "...",
     "success": true}

Classification policy (mirrors the production checkers this tool generalizes):
only write/edit payloads sight lines as authored; only tool outputs sight
lines as external.  Thinking blocks and chat messages are not sighted.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..events import Event, parse_ts

_WRITE_NAMES = {"write", "muse.write"}
_EDIT_NAMES = {"edit", "muse.edit"}


def _as_dict(value) -> dict | None:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (ValueError, TypeError):
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def load_file(path: str | Path) -> list[Event]:
    path = Path(path)
    records: list[dict] = []
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                records.append(rec)

    session_id = path.stem
    for rec in records:
        if rec.get("type") == "session_header" and rec.get("session_id"):
            session_id = str(rec["session_id"])
            break

    # First pass: which tool calls succeeded?
    success: dict[str, bool] = {}
    for rec in records:
        item = _as_dict(rec.get("item"))
        if item and item.get("type") == "function_call_output":
            call_id = item.get("call_id")
            if call_id:
                success[str(call_id)] = bool(item.get("success", True))

    events: list[Event] = []
    for rec in records:
        ts_raw = rec.get("created_at")
        if not ts_raw:
            continue
        try:
            ts = parse_ts(str(ts_raw))
        except ValueError:
            continue
        item = _as_dict(rec.get("item"))
        if item is None:
            events.append(Event(ts=ts, session_id=session_id, kind="meta"))
            continue

        itype = item.get("type")
        if itype == "function_call":
            name = str(item.get("name", ""))
            args = _as_dict(item.get("arguments")) or {}
            call_id = str(item.get("call_id", ""))
            ok = success.get(call_id, True)
            if name in _WRITE_NAMES and "path" in args and "content" in args:
                events.append(Event(
                    ts=ts, session_id=session_id, kind="write",
                    path=str(args["path"]), content=str(args["content"]),
                    mode=str(args.get("mode", "overwrite")), ok=ok,
                ))
            elif (name in _EDIT_NAMES and "path" in args
                    and "old_text" in args and "new_text" in args):
                events.append(Event(
                    ts=ts, session_id=session_id, kind="edit",
                    path=str(args["path"]), old=str(args["old_text"]),
                    new=str(args["new_text"]), ok=ok,
                ))
            else:
                events.append(Event(ts=ts, session_id=session_id, kind="meta"))
        elif itype == "function_call_output":
            output = item.get("output")
            if isinstance(output, (dict, list)):
                output = json.dumps(output, ensure_ascii=False)
            events.append(Event(
                ts=ts, session_id=session_id, kind="visible",
                text=str(output) if output is not None else "",
            ))
        elif "text" in item and "role" in item:
            # Chat message: not sighted (see module docstring), but its text
            # is kept so anchor slicing can find the first repo mention,
            # mirroring how submission bundles cut sessions.
            events.append(Event(
                ts=ts, session_id=session_id, kind="meta",
                text=str(item["text"]),
            ))
        elif itype == "thinking":
            events.append(Event(
                ts=ts, session_id=session_id, kind="meta",
                text=str(item.get("thinking", "")),
            ))
        else:
            events.append(Event(ts=ts, session_id=session_id, kind="meta"))

    events.sort(key=lambda e: e.ts)
    return events
