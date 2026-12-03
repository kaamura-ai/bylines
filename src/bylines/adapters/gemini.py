"""Gemini CLI adapter: ~/.gemini/tmp/<project>/chats/session-*.jsonl.

Format notes (established from public research; Google publishes no
stable spec for the on-disk recorder format, so parsing is defensive):

  - Sessions are written by ChatRecordingService
    (packages/core/src/services/chatRecordingService.ts in
    google-gemini/gemini-cli; types in chatRecordingTypes.ts).
    Cross-checked against agent-top-core's harness/gemini.rs (which
    reads the @google/gemini-cli-core 0.58.0 recorder), the
    agent-history gemini-format.md (verified from real session files,
    Dec 2025) and deja's session-format registry (verified 2026-11).
  - JSONL since 0.39 (legacy sessions are a single JSON document with
    the same fields plus a "messages" array; those are read too).
    The first line is session metadata: {"sessionId", "projectHash",
    "startTime", "lastUpdated", "kind": "main"|"subagent"}.  Subagent
    transcripts live in chats/<parent sessionId>/<id>.jsonl in the
    same format and are loaded exactly the same way.
  - A message is {"id", "timestamp", "type", "content", ...} with
    type one of user / gemini / info / error / warning.  "content" is
    a string or a list of GenAI parts: {"text"}, {"functionCall"},
    {"functionResponse"}, {"inlineData", ...}.  A part carrying
    "thought": true, and a gemini message's "thoughts" array
    ({subject, description, timestamp}), are reasoning: never sighted
    and never retained.
  - Gemini messages carry "toolCalls" once their calls complete:
    {"id", "name", "args", "result", "status", "timestamp",
    "displayName"?, "description"?, ...} (ToolCallRecord).  "result"
    is a PartListUnion whose parts wrap {"functionResponse":
    {"id", "name", "response": {"output": ...} | {"error": ...}}};
    "status" is "success" on success, "error" / "cancelled" / ...
    otherwise.  Tool results also reach the model as "user" messages
    whose content parts carry "functionResponse"; a result already
    sighted from a toolCalls entry (same id) is not sighted twice.
  - The file is a log of mutations, not a pure event stream (the
    recorder's own loader semantics, mirrored here): a message line
    is appended again in full whenever the recorder updates it, so
    messages are deduplicated by "id" with the latest line winning;
    {"$set": {...}} updates metadata (a "$set" carrying "messages"
    replaces the whole message set); {"$patch": {...}} merges a
    content / toolCall-result patch into an earlier message (with
    "updates", "removeIds" and "orderIds" variants);
    {"$rewindTo": "<id>"} drops that message and everything after it.

Writing tools (names and argument keys per the official Gemini CLI
tool reference): "write_file" {file_path, content} writes a whole
file; "replace" (display name Edit) {file_path, old_string,
new_string, instruction, allow_multiple?} edits one - with an empty
old_string it creates the file with new_string as its content, so it
is replayed as a write.  Shell ("run_shell_command") is NOT a writing
channel, mirroring the other adapters: only its output is sighted,
as external.  Tool outputs and file reads are sighted as "visible"
(external); chat text rides on meta events only, so anchor slicing
can find the first repo mention without classifying prose as code.

Unverified details, handled defensively: the exact status vocabulary
beyond success / error / cancelled; functionCall parts appearing in
message content (part of the GenAI part union and handled by other
parsers, but the recorder normally lifts calls into "toolCalls");
alternate argument spellings (path / filePath / old_text / new_text
and friends, accepted as in the Claude Code adapter); the
"resultDisplay" fallback string some versions put on a tool call.

Validation status: NOT validated against a live write-bearing
session. Google retired Gemini CLI for individual accounts on
2026-06-18 ("Login with Google" no longer works for the CLI), so
sessions can now only be produced under an enterprise Code Assist
licence or a paid Gemini API key. By decision on 2026-12-04 this
adapter ships provisional in v1.0 rather than chase a paid capture;
for individuals, Google's successor Antigravity CLI is the
live-validated Google harness.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..events import Event, parse_ts

_WRITE_NAMES = {"write_file", "write", "writefile", "create_file"}
_EDIT_NAMES = {"replace", "edit", "smart_edit", "str_replace"}
_OK_STATUSES = {"success", "succeeded", "ok", "completed", "complete"}
_BAD_STATUSES = {"error", "failed", "failure", "cancelled", "canceled",
                 "aborted", "rejected"}
# A call in one of these states has not (yet) produced its effect:
# an "awaiting_approval" write never touched the file, and an
# "executing" one may or may not have.  Neither may be replayed as
# applied (audit F3).
_NONTERMINAL_STATUSES = {"awaiting_approval", "awaitingapproval",
                         "executing", "pending", "in_progress",
                         "in-progress", "running", "queued",
                         "scheduled", "validating", "confirming",
                         "awaiting", "started", "working"}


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


def _parse_ts(value, fallback):
    if value:
        try:
            return parse_ts(str(value))
        except ValueError:
            pass
    return fallback


def _response_text(response) -> str:
    """Text of a functionResponse "response" payload."""
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        for key in ("output", "error"):
            val = response.get(key)
            if isinstance(val, str) and val:
                return val
            if val is not None and not isinstance(val, (dict, list)):
                return str(val)
        if response:
            return json.dumps(response, ensure_ascii=False)
        return ""
    if isinstance(response, list):
        return "\n".join(_part_text(part) for part in response)
    return ""


def _part_text(part) -> str:
    """Visible text carried by one GenAI part ("" when it has none)."""
    if isinstance(part, str):
        return part
    if not isinstance(part, dict):
        return ""
    if "functionResponse" in part:
        fr = part.get("functionResponse")
        if isinstance(fr, dict):
            return _response_text(fr.get("response"))
        return ""
    if isinstance(part.get("text"), str) and not part.get("thought"):
        return part["text"]
    return ""


def _result_text(result) -> str:
    """Visible text of a ToolCallRecord "result" (a PartListUnion)."""
    if result is None:
        return ""
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        return "\n".join(t for t in (_part_text(p) for p in result) if t)
    if isinstance(result, dict):
        text = _part_text(result)
        if text:
            return text
        return _response_text(result)
    return ""


def _result_ids(result) -> set[str]:
    """functionResponse ids inside a PartListUnion result, if any."""
    ids: set[str] = set()
    parts = result if isinstance(result, list) else [result]
    for part in parts:
        if isinstance(part, dict) and isinstance(
                part.get("functionResponse"), dict):
            fid = part["functionResponse"].get("id")
            if fid:
                ids.add(str(fid))
    return ids


def _result_failed(result) -> bool:
    """True when a PartListUnion result carries an error response."""
    parts = result if isinstance(result, list) else [result]
    for part in parts:
        if isinstance(part, dict) and isinstance(
                part.get("functionResponse"), dict):
            response = part["functionResponse"].get("response")
            if isinstance(response, dict) and response.get("error"):
                return True
    return False


def _call_ok(call: dict) -> bool:
    status = call.get("status")
    if isinstance(status, str) and status.strip():
        s = status.strip().lower()
        if s in _OK_STATUSES:
            return not _result_failed(call.get("result"))
        if s in _BAD_STATUSES or s in _NONTERMINAL_STATUSES:
            return False
        # Unknown status vocabulary: fall through to the result.
    result = call.get("result")
    if result is None:
        # No terminal status and no result: the call's effect is
        # unconfirmed, so it must not be replayed as applied (F3).
        return False
    return not _result_failed(result)


def _first(args: dict, *keys: str):
    for key in keys:
        if args.get(key) is not None:
            return args[key]
    return None


def _emit_tool_call(call: dict, name: str, args: dict, ok: bool, ts,
                    session_id: str, events: list[Event],
                    sighted_ids: set[str]) -> bool:
    """Emit the write/edit for one tool call, then sight its result."""
    made = False
    fpath = _first(args, "file_path", "path", "filePath", "absolute_path",
                   "filename")
    if name in _WRITE_NAMES:
        content = args.get("content")
        if fpath and content is not None:
            events.append(Event(ts=ts, session_id=session_id, kind="write",
                                path=str(fpath), content=str(content),
                                ok=ok))
            made = True
    elif name in _EDIT_NAMES:
        old = _first(args, "old_string", "old_text", "old_str", "old")
        new = _first(args, "new_string", "new_text", "new_str", "new")
        if fpath and old is not None:
            if old == "" and new:
                # `replace` with an empty old_string creates the file.
                events.append(Event(ts=ts, session_id=session_id,
                                    kind="write", path=str(fpath),
                                    content=str(new), ok=ok))
            else:
                extra = {"replace_all": True} \
                    if args.get("allow_multiple") else {}
                events.append(Event(ts=ts, session_id=session_id,
                                    kind="edit", path=str(fpath),
                                    old=str(old), new=str(new or ""),
                                    ok=ok, extra=extra))
            made = True

    result_text = _result_text(call.get("result"))
    if not result_text and isinstance(call.get("resultDisplay"), str):
        result_text = call["resultDisplay"]
    if result_text:
        events.append(Event(ts=ts, session_id=session_id, kind="visible",
                            text=result_text))
        sighted_ids.update(_result_ids(call.get("result")))
        made = True
    return made


def _collect_messages(records: list[dict]) -> tuple[dict, dict]:
    """Fold the mutation log into (metadata, ordered messages by id).

    Mirrors the recorder's own loader: latest line wins per message
    id, "$set" with "messages" replaces the set, "$patch" merges into
    an earlier message, "$rewindTo" truncates from its target on.
    """
    metadata: dict = {}
    messages: dict[str, dict] = {}

    def add_message(msg) -> None:
        if isinstance(msg, dict) and isinstance(msg.get("id"), str):
            messages[msg["id"]] = msg

    def apply_patch(patch) -> None:
        if not isinstance(patch, dict):
            return
        pid = patch.get("id")
        if isinstance(pid, str) and pid in messages:
            msg = messages[pid]
            if patch.get("content") is not None:
                msg["content"] = patch["content"]
            if isinstance(patch.get("toolCalls"), list) and isinstance(
                    msg.get("toolCalls"), list):
                by_id = {str(tc.get("id")): tc for tc in msg["toolCalls"]
                         if isinstance(tc, dict)}
                for tc_patch in patch["toolCalls"]:
                    if not isinstance(tc_patch, dict):
                        continue
                    tc = by_id.get(str(tc_patch.get("id")))
                    if tc is None:
                        continue
                    if "result" in tc_patch:
                        tc["result"] = tc_patch["result"]
                    if "status" in tc_patch:
                        tc["status"] = tc_patch["status"]
        if isinstance(patch.get("updates"), list):
            for update in patch["updates"]:
                apply_patch(update)
        if isinstance(patch.get("removeIds"), list):
            for rid in patch["removeIds"]:
                messages.pop(str(rid), None)
        if isinstance(patch.get("orderIds"), list):
            order = [str(i) for i in patch["orderIds"] if i in messages]
            if order:
                prefix = [(k, v) for k, v in messages.items()
                          if k not in set(order)]
                reordered = dict(prefix)
                for oid in order:
                    reordered[oid] = messages[oid]
                messages.clear()
                messages.update(reordered)

    for rec in records:
        if isinstance(rec.get("$rewindTo"), str):
            target = rec["$rewindTo"]
            if target in messages:
                keys = list(messages)
                for key in keys[keys.index(target):]:
                    del messages[key]
            # An unknown target drops nothing: clearing everything
            # would diverge from the recorder's contract ("drops
            # that message and everything after it") and only ever
            # manufactures wrong-FAILs (audit F9).
        elif isinstance(rec.get("$patch"), dict):
            apply_patch(rec["$patch"])
        elif isinstance(rec.get("id"), str) and "$set" not in rec:
            add_message(rec)
        elif isinstance(rec.get("$set"), dict):
            update = rec["$set"]
            if isinstance(update.get("messages"), list):
                messages.clear()
                for msg in update["messages"]:
                    add_message(msg)
            for key in ("sessionId", "projectHash", "startTime",
                        "lastUpdated", "kind"):
                if key in update:
                    metadata[key] = update[key]
        elif rec.get("sessionId") and rec.get("projectHash"):
            for key in ("sessionId", "projectHash", "startTime",
                        "lastUpdated", "kind"):
                if key in rec:
                    metadata[key] = rec[key]
            if isinstance(rec.get("messages"), list):
                for msg in rec["messages"]:
                    add_message(msg)
    return metadata, messages


def _read_records(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    records: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict):
            records.append(rec)
    if not any(isinstance(r.get("id"), str) or r.get("messages")
               for r in records):
        # Legacy session-*.json: one pretty-printed JSON document.
        try:
            whole = json.loads(text)
        except json.JSONDecodeError:
            whole = None
        if isinstance(whole, dict):
            records = [whole]
    return records


def load_file(path: str | Path) -> list[Event]:
    path = Path(path)
    records = _read_records(path)
    metadata, messages = _collect_messages(records)

    session_id = str(metadata.get("sessionId") or path.stem)
    session_start = _parse_ts(metadata.get("startTime"), None)

    # Pass 1: functionResponse id/name -> queue of outcomes, for
    # content-part calls whose success is only visible in the
    # following user message.  Outcomes are queued in file order and
    # consumed in call order: keying by name with last-wins would let
    # a later call's success resurrect an earlier failed call of the
    # same tool (audit F4).
    response_failed: dict[str, list[bool]] = {}
    for msg in messages.values():
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict):
                continue
            fr = part.get("functionResponse")
            if isinstance(fr, dict):
                response = fr.get("response")
                failed = isinstance(response, dict) and bool(
                    response.get("error"))
                for key in (fr.get("id"), fr.get("name")):
                    if key:
                        response_failed.setdefault(str(key),
                                                   []).append(failed)

    # Pass 2: emit events in conversation order.
    events: list[Event] = []
    sighted_ids: set[str] = set()
    last_ts = session_start
    for msg in messages.values():
        ts = _parse_ts(msg.get("timestamp"), last_ts)
        if ts is None:
            continue
        last_ts = ts
        emitted = False

        texts: list[str] = []
        part_calls: list[dict] = []
        content = msg.get("content")
        if isinstance(content, str) and content:
            texts.append(content)
        elif isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if isinstance(part.get("text"), str):
                    # Thought parts are reasoning: never retained.
                    if not part.get("thought") and part["text"]:
                        texts.append(part["text"])
                elif isinstance(part.get("functionCall"), dict):
                    part_calls.append(part["functionCall"])
                elif isinstance(part.get("functionResponse"), dict):
                    fr = part["functionResponse"]
                    fid = fr.get("id")
                    if fid and str(fid) in sighted_ids:
                        continue        # already sighted via toolCalls
                    text = _response_text(fr.get("response"))
                    if text:
                        events.append(Event(ts=ts, session_id=session_id,
                                            kind="visible", text=text))
                        emitted = True
                    if fid:
                        sighted_ids.add(str(fid))
        if texts:
            events.append(Event(ts=ts, session_id=session_id, kind="meta",
                                text="".join(texts)))
            emitted = True

        tool_calls = msg.get("toolCalls")
        if isinstance(tool_calls, list) and tool_calls:
            for call in tool_calls:
                if not isinstance(call, dict):
                    continue
                name = str(call.get("name") or
                           call.get("displayName") or "")
                args = _as_dict(call.get("args")) or \
                    _as_dict(call.get("arguments")) or \
                    _as_dict(call.get("input")) or {}
                call_ts = _parse_ts(call.get("timestamp"), ts)
                emitted = _emit_tool_call(
                    call, name, args, _call_ok(call), call_ts,
                    session_id, events, sighted_ids) or emitted
        elif part_calls:
            # Defensive: calls left in content parts (no toolCalls).
            for fc in part_calls:
                name = str(fc.get("name") or "")
                args = _as_dict(fc.get("args")) or \
                    _as_dict(fc.get("arguments")) or {}
                ok = True
                queue = None
                if fc.get("id") and response_failed.get(str(fc["id"])):
                    queue = response_failed[str(fc["id"])]
                elif response_failed.get(name):
                    queue = response_failed[name]
                if queue:
                    ok = not queue.pop(0)
                emitted = _emit_tool_call(
                    fc, name, args, ok, ts, session_id, events,
                    sighted_ids) or emitted

        if not emitted:
            events.append(Event(ts=ts, session_id=session_id, kind="meta"))
    return events
