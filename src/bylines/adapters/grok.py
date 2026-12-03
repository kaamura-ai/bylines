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
  - Live validation (2026-12-04, write-bearing session, model
    grok-4.7): for local tools the arguments ride in rawInput on
    the tool_call itself as a plain dict, and the tool name is the
    tool_call's title (also in _meta["x.ai/tool"]["name"]).  The
    ACP diff content ({type: "diff", path, oldText, newText})
    arrives on tool_call_update records, whose rawInput is
    variant-wrapped ({"variant": "SearchReplace", ...,
    "replace_all": ...}).  Grok created the file through
    search_replace with an empty old_string - not through write -
    so an empty old_string (or an empty oldText in a diff) is
    replayed as a write, mirroring the Gemini adapter: as an edit
    it would be dropped by replay as a change to a never-written
    file, losing the file and every later edit to it.  A second
    live session the same day captured the write tool itself:
    title "write", a plain rawInput {file_path, content}, and a
    variant-wrapped update ({"variant": "Write", ...}) whose diff
    carries oldText "" for a creation.  Both writing tools are
    therefore live-validated; extraction stays defensive (rawInput
    dict or JSON string, possibly nested, diff entries,
    locations[]).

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
_SUCCESS_STATUSES = {"completed", "complete", "success", "succeeded",
                     "ok", "done"}


def _epoch_dt(rec: dict, update: dict) -> datetime | None:
    """Convert an epoch timestamp, rejecting absurd values (F5).

    Session files are untrusted input: an out-of-range value must
    skip the record, not raise out of load_file (which would abort
    the whole verify) or silently remap to a distant year.
    """
    def conv(value: float, scale: float) -> datetime | None:
        try:
            dt = datetime.fromtimestamp(value / scale,
                                        tz=timezone.utc)
        except (ValueError, OverflowError, OSError):
            return None
        if dt.year < 2000 or dt.year > 2100:
            return None
        return dt

    us = rec.get("timestamp_us")
    if isinstance(us, (int, float)) and us:
        r = conv(us, 1_000_000)
        if r is not None:
            return r
    ts = rec.get("timestamp")
    if isinstance(ts, (int, float)) and ts:
        r = conv(ts, 1)
        if r is not None:
            return r
    params = rec.get("params")
    meta = params.get("_meta") if isinstance(params, dict) else None
    if isinstance(meta, dict):
        ms = meta.get("agentTimestampMs")
        if isinstance(ms, (int, float)) and ms:
            return conv(ms, 1000)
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


def _emit_tool_call(update: dict, ts, session_id: str,
                    outcomes: dict[str, bool],
                    events: list[Event]) -> bool:
    call_id = str(update.get("toolCallId") or "")
    ok = outcomes.get(call_id)
    if ok is None:
        # No tool_call_update at all: only a terminal success status
        # on the call record itself confirms the call was applied.
        ok = str(update.get("status") or "").lower() in _SUCCESS_STATUSES
    kind = str(update.get("kind") or "").lower()
    args = _as_args(update.get("rawInput"))
    name = ""
    if args:
        name = str(args.get("name") or args.get("tool_name") or "")
    if not name:
        raw_out_name = update.get("name")
        if isinstance(raw_out_name, str):
            name = raw_out_name
    if not name:
        # Live builds put the tool name in the tool_call's title
        # (e.g. "search_replace"); update records use the title as a
        # label instead, but those never reach this function.
        title = update.get("title")
        if isinstance(title, str) and title in _WRITE_TOOLS | _EDIT_TOOLS:
            name = title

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
            if old is None or (old == "" and new):
                # A null oldText is a creation; so is an empty one
                # (search_replace with an empty old_string creates
                # the file - live session, 2026-12-04).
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
            if old == "" and new:
                # search_replace with an empty old_string creates
                # the file (the tool itself reports "has been
                # created"); replayed as an edit it would be
                # skipped as a change to a never-written file,
                # losing the file and every later edit to it
                # (live session, 2026-12-04).
                events.append(Event(
                    ts=ts, session_id=session_id, kind="write",
                    path=str(fpath), content=str(new), ok=ok))
                return True
            extra = {"replace_all": True} \
                if args.get("replace_all") else {}
            events.append(Event(
                ts=ts, session_id=session_id, kind="edit",
                path=str(fpath), old=str(old),
                new=str(new or ""), ok=ok, extra=extra))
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
    # Pass 1: toolCallId -> confirmed success, from tool_call_update
    # records (in file order; the last update for a call wins, since
    # ACP streams in_progress updates before the terminal one).  A
    # write/edit call with no confirming update is NOT applied: the
    # tool_call record alone only proves the call started, and a
    # session that ends mid-call leaves exactly that shape (F6).
    outcomes: dict[str, bool] = {}
    for rec in records:
        params = rec.get("params")
        if not isinstance(params, dict):
            continue
        update = params.get("update")
        if not isinstance(update, dict):
            continue
        if update.get("sessionUpdate") == "tool_call_update":
            status = str(update.get("status") or "").lower()
            outcomes[str(update.get("toolCallId") or "")] = \
                status in _SUCCESS_STATUSES

    events: list[Event] = []
    for rec in records:
        params = rec.get("params")
        if not isinstance(params, dict):
            continue
        if params.get("sessionId"):
            session_id = str(params["sessionId"])
        update = params.get("update")
        if not isinstance(update, dict):
            continue
        ts = _epoch_dt(rec, update)
        if ts is None:
            continue
        su = update.get("sessionUpdate")
        emitted = False
        if su == "tool_call":
            emitted = _emit_tool_call(update, ts, session_id, outcomes,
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
