"""Grok Build adapter: ~/.grok/sessions/<url-escaped cwd>/<session-id>/.

Format notes (established from first-party local evidence, Grok Build
1.0.92, 2026-12-03; no public spec exists, so parsing is defensive):

  - A session directory holds several files.  The bylines CLI collects
    *.jsonl recursively and calls this adapter once per file, so
    load_file dispatches on the file name:
      updates.jsonl     - the primary source (see below)
      events.jsonl      - lifecycle log; only timestamps are used
      chat_history.jsonl, rewind_points.jsonl, *.lock-adjacent files -
                          no per-record timestamps, and everything they
                          carry is duplicated (timestamped) in
                          updates.jsonl, so they yield no events.
  - updates.jsonl is an ACP (Agent Client Protocol) notification log:
    every line is {"timestamp" (epoch s), "timestamp_us", "method":
    "session/update", "params": {"sessionId", "update": {...}}}.
    The update is discriminated by update.sessionUpdate:
      "tool_call"        {toolCallId, title, kind, status, rawInput,
                          content, locations}
      "tool_call_update" {toolCallId, status, rawOutput, content}
      "user_message_chunk" / "agent_message_chunk" {content}
      "turn_completed" and others (timestamp only)
    Timestamps also ride in params._meta.agentTimestampMs;
    timestamp_us is preferred when present.
  - The session's tool_definitions.json (same directory) fixes the
    tool vocabulary and argument schemas.  The writing tools are
      write          {file_path, content}
      search_replace {file_path, old_string, new_string, replace_all}
    run_terminal_command is a shell: as with every harness bylines
    reads, shell work is not a writing channel - its output is sighted
    as external and files created through the shell do not count as
    authored.
  - Tool-call argument carriage for *local* tools is the one part not
    yet observed in a live write-bearing session (the local sample
    sessions only contain backend x_search calls, whose rawInput is a
    variant stub, and a capture attempt on 2026-12-03 hit Grok Build's
    exhausted usage balance, 402).  Extraction is therefore defensive:
    arguments are searched in rawInput (dict or JSON string, possibly
    nested), in ACP diff content entries ({type: "diff", path,
    oldText, newText} - a null oldText is a creation), and in
    locations[].  A real write-bearing session must be diffed against
    this adapter before the harness is called verified; see ROADMAP.

Sighting rules mirror the other adapters: tool outputs are visible
(external); chat text rides on meta events only; reasoning is never
sighted - chat_history reasoning records carry encrypted_content and
are not read at all.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ..events import Event, parse_ts

_WRITE_TOOLS = {"write", "create_file", "write_file"}
_EDIT_TOOLS = {"search_replace", "edit", "edit_file", "replace"}


def _epoch_dt(rec: dict, update: dict) -> datetime | None:
    us = rec.get("timestamp_us")
    if isinstance(us, (int, float)) and us:
        return datetime.fromtimestamp(us / 1_000_000, tz=timezone.utc)
    ts = rec.get("timestamp")
    if isinstance(ts, (int, float)) and ts:
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    meta = (rec.get("params") or {}).get("_meta") or {}
    ms = meta.get("agentTimestampMs")
    if isinstance(ms, (int, float)) and ms:
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
    return None


def _as_args(raw) -> dict | None:
    """Best-effort extraction of a tool-argument dict from rawInput."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return None
    if not isinstance(raw, dict):
        return None
    if any(k in raw for k in ("file_path", "content", "old_string",
                              "target_file", "command")):
        return raw
    for key in ("input", "args", "arguments", "tool_input", "params"):
        nested = _as_args(raw.get(key))
        if nested is not None:
            return nested
    return None


def _text_of(content) -> str:
    """Flatten ACP-ish content (str | block | block list) to text."""
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        if isinstance(content.get("text"), str):
            return content["text"]
        inner = content.get("content")
        if inner is not None:
            return _text_of(inner)
        return ""
    if isinstance(content, list):
        return "\n".join(t for t in (_text_of(b) for b in content) if t)
    return ""


def _output_text(raw) -> str:
    if isinstance(raw, str):
        return raw
    if isinstance(raw, dict):
        for key in ("output", "text", "result"):
            if isinstance(raw.get(key), str):
                return raw[key]
        return _text_of(raw.get("content")) if raw.get("content") else ""
    return ""


def _emit_tool_call(update: dict, ts, session_id: str, failed: set[str],
                    events: list[Event]) -> bool:
    call_id = str(update.get("toolCallId") or "")
    ok = call_id not in failed
    kind = str(update.get("kind") or "").lower()
    args = _as_args(update.get("rawInput"))
    name = ""
    if args:
        name = str(args.get("name") or args.get("tool_name") or "")
    if not name:
        raw_out_name = update.get("name")
        if isinstance(raw_out_name, str):
            name = raw_out_name

    fpath = None
    if args:
        fpath = args.get("file_path") or args.get("target_file") \
            or args.get("path")
    locations = update.get("locations")
    if not fpath and isinstance(locations, list) and locations:
        first = locations[0]
        if isinstance(first, dict) and first.get("path"):
            fpath = first["path"]

    emitted = False
    # ACP diff content is the most explicit carriage: prefer it.
    content = update.get("content")
    if isinstance(content, list):
        for entry in content:
            if not isinstance(entry, dict) or entry.get("type") != "diff":
                continue
            dpath = entry.get("path") or fpath
            old, new = entry.get("oldText"), entry.get("newText")
            if not dpath or new is None:
                continue
            if old is None:
                events.append(Event(
                    ts=ts, session_id=session_id, kind="write",
                    path=str(dpath), content=str(new), ok=ok))
            else:
                events.append(Event(
                    ts=ts, session_id=session_id, kind="edit",
                    path=str(dpath), old=str(old), new=str(new), ok=ok))
            emitted = True
    if emitted:
        return True

    if args and fpath:
        # Argument shape is the strongest signal (only the write tool
        # carries a full content payload; only the edit tool carries
        # old_string), so it outranks the tool name / ACP kind, either
        # of which may be absent or coarse in a given build.
        old = args.get("old_string", args.get("old_text"))
        new = args.get("new_string", args.get("new_text"))
        if old is not None and (name in _EDIT_TOOLS or name == ""
                                or kind == "edit"):
            events.append(Event(
                ts=ts, session_id=session_id, kind="edit",
                path=str(fpath), old=str(old),
                new=str(new or ""), ok=ok))
            return True
        if args.get("content") is not None and name not in _EDIT_TOOLS:
            events.append(Event(
                ts=ts, session_id=session_id, kind="write",
                path=str(fpath), content=str(args["content"]), ok=ok))
            return True
    return False


def _load_updates(path: Path) -> list[Event]:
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

    session_id = path.parent.name
    # Pass 1: toolCallId -> failure, from tool_call_update records.
    failed: set[str] = set()
    for rec in records:
        update = (rec.get("params") or {}).get("update") or {}
        if update.get("sessionUpdate") == "tool_call_update":
            if str(update.get("status") or "").lower() in (
                    "failed", "error", "cancelled", "canceled"):
                failed.add(str(update.get("toolCallId") or ""))

    events: list[Event] = []
    for rec in records:
        params = rec.get("params") or {}
        if params.get("sessionId"):
            session_id = str(params["sessionId"])
        update = params.get("update") or {}
        if not isinstance(update, dict):
            continue
        ts = _epoch_dt(rec, update)
        if ts is None:
            continue
        su = update.get("sessionUpdate")
        emitted = False
        if su == "tool_call":
            emitted = _emit_tool_call(update, ts, session_id, failed,
                                      events)
        elif su == "tool_call_update":
            text = _output_text(update.get("rawOutput")) \
                or _text_of(update.get("content"))
            if text:
                events.append(Event(ts=ts, session_id=session_id,
                                    kind="visible", text=text))
                emitted = True
        elif su in ("user_message_chunk", "agent_message_chunk"):
            text = _text_of(update.get("content"))
            if text:
                events.append(Event(ts=ts, session_id=session_id,
                                    kind="meta", text=text))
                emitted = True
        if not emitted:
            events.append(Event(ts=ts, session_id=session_id,
                                kind="meta"))
    return events


def _load_events_log(path: Path) -> list[Event]:
    events: list[Event] = []
    session_id = path.parent.name
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict):
                continue
            if rec.get("session_id"):
                session_id = str(rec["session_id"])
            raw_ts = rec.get("ts")
            if not raw_ts:
                continue
            try:
                ts = parse_ts(str(raw_ts))
            except ValueError:
                continue
            events.append(Event(ts=ts, session_id=session_id,
                                kind="meta"))
    return events


def load_file(path: str | Path) -> list[Event]:
    path = Path(path)
    if path.name == "updates.jsonl":
        return _load_updates(path)
    if path.name == "events.jsonl":
        return _load_events_log(path)
    # chat_history.jsonl (no timestamps; duplicated by updates.jsonl),
    # rewind_points.jsonl and anything else: no events.
    return []
