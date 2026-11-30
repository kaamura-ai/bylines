"""Claude Code adapter: ~/.claude/projects/<project>/<session>.jsonl.

Format notes (from public research on Claude Code's session storage;
Anthropic publishes no stable spec, so parsing is defensive):

  - One JSON object per line.  Common fields: type, timestamp
    (ISO-8601), sessionId, cwd, uuid.
  - "assistant" lines wrap an API message: message.content[] holds
    text / thinking / tool_use blocks.  A tool_use block is
    {"type": "tool_use", "id": ..., "name": ..., "input": {...}}.
  - "user" lines carry the next turn: message.content[] holds text
    blocks and tool_result blocks {"type": "tool_result",
    "tool_use_id": ..., "is_error": bool,
    "content": str | [{"type": "text", "text": ...}]}.
  - Write / Edit / MultiEdit inputs use file_path + content /
    old_string / new_string (the path / old_text / new_text spellings
    are also accepted).
  - Subagent transcripts live in <session>/subagents/*.jsonl in the
    same format; the CLI collects *.jsonl recursively, so passing a
    project directory picks them up automatically.

Sighting rules mirror the Muse adapter: tool_result text is visible
(external); chat text rides on meta events only, so anchor slicing can
find the first repo mention without classifying prose as code.
Thinking blocks are never sighted and their text is not retained.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..events import Event, parse_ts


def _result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "\n".join(parts)
    return ""


def load_file(path: str | Path) -> list[Event]:
    path = Path(path)
    records: list[dict] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                records.append(rec)

    # Pass 1: tool_use_id -> is_error, from tool_result blocks.
    errors: dict[str, bool] = {}
    for rec in records:
        msg = rec.get("message")
        if not isinstance(msg, dict):
            continue
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                errors[str(block.get("tool_use_id"))] = bool(
                    block.get("is_error"))

    # Pass 2: emit events in file order.
    events: list[Event] = []
    for rec in records:
        raw_ts = rec.get("timestamp")
        if not raw_ts:
            continue
        try:
            ts = parse_ts(str(raw_ts))
        except ValueError:
            continue
        session_id = str(rec.get("sessionId") or path.stem)
        msg = rec.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        emitted = False

        if isinstance(content, str) and content:
            events.append(Event(ts=ts, session_id=session_id, kind="meta",
                                text=content))
            emitted = True
        elif isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "tool_use":
                    emitted = _emit_tool_use(block, ts, session_id,
                                             errors, events) or emitted
                elif btype == "tool_result":
                    events.append(Event(
                        ts=ts, session_id=session_id, kind="visible",
                        text=_result_text(block.get("content"))))
                    emitted = True
                elif btype == "text" and block.get("text"):
                    events.append(Event(ts=ts, session_id=session_id,
                                        kind="meta",
                                        text=str(block["text"])))
                    emitted = True
        if not emitted:
            events.append(Event(ts=ts, session_id=session_id, kind="meta"))
    return events


def _emit_tool_use(block: dict, ts, session_id: str,
                   errors: dict[str, bool], events: list[Event]) -> bool:
    name = block.get("name")
    inp = block.get("input")
    if not isinstance(inp, dict):
        return False
    ok = not errors.get(str(block.get("id")), False)
    fpath = inp.get("file_path") or inp.get("path")

    if name == "Write" and fpath and inp.get("content") is not None:
        events.append(Event(ts=ts, session_id=session_id, kind="write",
                            path=str(fpath), content=str(inp["content"]),
                            ok=ok))
        return True
    if name == "Edit" and fpath:
        old = inp.get("old_string", inp.get("old_text"))
        new = inp.get("new_string", inp.get("new_text"))
        if old is not None:
            events.append(Event(ts=ts, session_id=session_id, kind="edit",
                                path=str(fpath), old=str(old),
                                new=str(new or ""), ok=ok))
            return True
    if name == "MultiEdit" and fpath and isinstance(inp.get("edits"), list):
        made = False
        for entry in inp["edits"]:
            if not isinstance(entry, dict):
                continue
            old = entry.get("old_string", entry.get("old_text"))
            new = entry.get("new_string", entry.get("new_text"))
            if old is None:
                continue
            events.append(Event(ts=ts, session_id=session_id, kind="edit",
                                path=str(fpath), old=str(old),
                                new=str(new or ""), ok=ok))
            made = True
        return made
    return False
