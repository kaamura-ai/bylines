"""Antigravity CLI (agy) adapter: brain/<uuid>/.system_generated/logs.

Format notes (established 2026-12-03 from public sources and the
local agy 1.5.20 binary's own embedded guide; see the spike addendum
in the goal workspace, antigravity-spike-addendum.md):

agy writes, per conversation, a plaintext JSONL transcript at
``~/.gemini/antigravity-cli/brain/<uuid>/.system_generated/logs/`` -
``transcript_full.jsonl`` (complete) next to a condensed
``transcript.jsonl`` whose long fields are truncated behind
``truncated_fields`` markers.  This adapter targets the ``_full``
file; the condensed one is accepted but its truncated payloads will
simply fail to reproduce (a safe wrong-FAIL, never a wrong-PASS).

Each record is one step::

    {"step_index": int, "source": "USER_EXPLICIT"|"MODEL"|"SYSTEM",
     "type": "USER_INPUT"|"PLANNER_RESPONSE"|"CODE_ACTION"|...,
     "status": ..., "created_at": "<RFC3339>",
     "content": "...", "tool_calls": [...], "error": ...}

Records must be ordered by ``step_index`` (file order is not step
order).  The conversation id is the brain directory name; records do
not carry it.  ``PLANNER_RESPONSE`` records carry ``tool_calls``:

    {"name": "write_to_file"|"write_file",
     "args": {"CodeContent": "<full file content>",
              "TargetFile": "<absolute path>", "Overwrite": bool}}

Argument values may be double-encoded JSON strings (a path arrives
as ``"\\"/abs/path\\""``); they are decoded one level when possible.

Two edit shapes are handled.  ``replace_file_content`` /
``multi_replace_file_content`` take line-range arguments
(``StartLine`` / ``EndLine`` / ``ReplacementContent``); to replay
them, this adapter tracks the content of files written earlier in
the same session and synthesizes the replaced segment as the
edit's ``old`` (an edit to a file the session never wrote is
sighted as visible instead, understating authorship - the safe
direction).  ``edit_file`` takes string-replace arguments
(``Target`` / ``Replacement``).

Live validation (2026-12-04, agy 1.5.20, print mode): a real
session's ``write_file`` call carries ``{Path, Content}`` and its
edit is ``edit_file`` with ``{Path, Target, Replacement}``; the
adapter reproduces the resulting file exactly.  A second live
session on 2026-12-05 re-confirmed ``write_file`` (replayed at
100% authored) and established that the line-range tools are not
in the CLI agent's toolset at all: asked to use
``replace_file_content``, the agent declined and named its
file-modification tools as ``edit_file``, ``write_file`` and
``run_command``.  The names survive in the binary's embedded
guide - presumably for the IDE surface - so the line-range
handling above stays as defensive support for transcripts from
other Antigravity surfaces.  Every writing tool the CLI itself
offers is live-validated.

Calls and results have no shared id: results arrive as later steps
(``CODE_ACTION``) correlated by position.  A call counts as applied
unless the next step carries an error - the weakest success signal
of any adapter here.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..events import Event, parse_ts

_WRITE_NAMES = {"write_to_file", "write_file", "create_file"}
_EDIT_RANGE_NAMES = {"replace_file_content"}
_MULTI_EDIT_NAMES = {"multi_replace_file_content"}
_EDIT_TEXT_NAMES = {"edit_file", "edit", "str_replace"}
_FAILED_STATUSES = {"error", "failed", "failure", "cancelled",
                    "canceled"}


def _decode(value):
    """Undo one level of JSON string encoding, when present."""
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (ValueError, TypeError):
            return value
        return parsed if isinstance(parsed, (str, int, float, bool)) \
            else value
    return value


def _args(call: dict) -> dict:
    args = call.get("args")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except (ValueError, TypeError):
            args = None
    if not isinstance(args, dict):
        return {}
    return {str(k): _decode(v) for k, v in args.items()}


def _first(args: dict, *keys: str):
    for key in keys:
        if args.get(key) is not None:
            return args[key]
    return None


def _as_int(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _step_failed(rec: dict) -> bool:
    if rec.get("error"):
        return True
    status = rec.get("status")
    return isinstance(status, str) \
        and status.strip().lower() in _FAILED_STATUSES


def _apply_range_edit(state: str, start: int, end: int,
                      replacement: str) -> tuple[str, str] | None:
    """(old_segment, new_state) for a 1-based inclusive line range."""
    lines = state.split("\n")
    if start < 1 or end < start or end > len(lines):
        return None
    old = "\n".join(lines[start - 1:end])
    new_lines = lines[:start - 1] + replacement.split("\n") \
        + lines[end:]
    return old, "\n".join(new_lines)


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
    # File order is not step order; sort by step_index.  Records
    # whose step_index is missing or not an integer go last, in
    # their original relative order (the sort is stable).  The key
    # is always an (int, int) pair - a mixed-type key crashes the
    # sort on malformed input, as the fuzz pass showed.
    def _step_key(rec: dict) -> tuple[int, int]:
        idx = _as_int(rec.get("step_index"))
        return (0, idx) if idx is not None else (1, 0)

    records.sort(key=_step_key)

    # Session id: brain/<uuid>/... - the uuid is the ancestor named
    # like a directory directly under "brain", else the file stem.
    session_id = path.stem
    for parent in path.parents:
        if parent.parent.name == "brain":
            session_id = parent.name
            break

    events: list[Event] = []
    tracked: dict[str, str] = {}
    for i, rec in enumerate(records):
        ts_raw = rec.get("created_at")
        if not ts_raw:
            continue
        try:
            ts = parse_ts(str(ts_raw))
        except ValueError:
            continue
        # Positional success correlation: the call counts as applied
        # unless the immediately following step reports an error.
        next_failed = i + 1 < len(records) and _step_failed(
            records[i + 1])
        ok = not next_failed and not _step_failed(rec)
        emitted = False

        content = rec.get("content")
        if isinstance(content, str) and content:
            if rec.get("source") == "USER_EXPLICIT":
                events.append(Event(ts=ts, session_id=session_id,
                                    kind="visible", text=content))
            else:
                events.append(Event(ts=ts, session_id=session_id,
                                    kind="meta", text=content))
            emitted = True

        calls = rec.get("tool_calls")
        if isinstance(calls, list):
            for call in calls:
                if not isinstance(call, dict):
                    continue
                emitted = _emit_call(call, ok, ts, session_id, tracked,
                                     events) or emitted
        if not emitted:
            events.append(Event(ts=ts, session_id=session_id,
                                kind="meta"))
    return events


def _emit_call(call: dict, ok: bool, ts, session_id: str,
               tracked: dict[str, str], events: list[Event]) -> bool:
    name = str(call.get("name") or "")
    args = _args(call)
    fpath = _first(args, "TargetFile", "targetFile", "file_path",
                   "path", "FilePath", "Path")

    if name in _WRITE_NAMES:
        content = _first(args, "CodeContent", "codeContent", "content",
                         "Content")
        if fpath and content is not None:
            events.append(Event(ts=ts, session_id=session_id,
                                kind="write", path=str(fpath),
                                content=str(content), ok=ok))
            if ok:
                tracked[str(fpath)] = str(content)
            return True
        return False

    if name in _EDIT_RANGE_NAMES or name in _MULTI_EDIT_NAMES:
        chunks = []
        if name in _MULTI_EDIT_NAMES:
            raw_chunks = _first(args, "ReplacementChunks",
                                "replacementChunks", "chunks")
            if isinstance(raw_chunks, list):
                chunks = [c for c in raw_chunks if isinstance(c, dict)]
        else:
            chunks = [args]
        made = False
        for chunk in chunks:
            made = _emit_range_edit(chunk, fpath, ok, ts, session_id,
                                    tracked, events) or made
        return made

    if name in _EDIT_TEXT_NAMES:
        old = _first(args, "old_string", "old_text", "OldString",
                     "old", "Target")
        new = _first(args, "new_string", "new_text", "NewString",
                     "new", "ReplacementContent", "Replacement")
        if fpath and old is not None:
            events.append(Event(ts=ts, session_id=session_id,
                                kind="edit", path=str(fpath),
                                old=str(old), new=str(new or ""),
                                ok=ok))
            return True
    return False


def _emit_range_edit(chunk: dict, fpath, ok: bool, ts,
                     session_id: str, tracked: dict[str, str],
                     events: list[Event]) -> bool:
    replacement = _first(chunk, "ReplacementContent",
                         "replacementContent")
    if not fpath or replacement is None:
        return False
    fpath = str(fpath)
    replacement = str(replacement)
    start = _as_int(_first(chunk, "StartLine", "startLine"))
    end = _as_int(_first(chunk, "EndLine", "endLine"))
    state = tracked.get(fpath)
    if state is None or start is None or end is None:
        # Cannot express this edit without the prior content: sight
        # the replacement text (external) and move on.
        if replacement:
            events.append(Event(ts=ts, session_id=session_id,
                                kind="visible", text=replacement))
            return True
        return False
    applied = _apply_range_edit(state, start, end, replacement)
    if applied is None:
        if replacement:
            events.append(Event(ts=ts, session_id=session_id,
                                kind="visible", text=replacement))
            return True
        return False
    old, new_state = applied
    events.append(Event(ts=ts, session_id=session_id, kind="edit",
                        path=fpath, old=old, new=replacement, ok=ok))
    if ok:
        tracked[fpath] = new_state
    return True
