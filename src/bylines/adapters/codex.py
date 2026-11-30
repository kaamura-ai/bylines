"""Codex adapter: ~/.codex/sessions/YYYY/MM/DD/rollout-<ts>-<id>.jsonl.

Format notes (cross-checked against the published codex-rs protocol
types and several independent parser write-ups; verified against CLI
versions 0.88-0.158, so parsing is defensive throughout):

  - Every line is {"timestamp", "type", "payload"}.  Top-level types
    include session_meta, response_item, event_msg, turn_context and
    compacted; anything else is ignored (but still timestamped).
  - session_meta (first line) carries payload.id and payload.cwd.
  - response_item payloads are discriminated by payload.type:
    "message" {role, content: [{type: input_text|output_text, text}]},
    "function_call" {name, arguments (a JSON string), call_id},
    "function_call_output" {call_id, output},
    "custom_tool_call" {name, input, call_id} - apply_patch arrives
    this way, with the patch text in "input",
    "custom_tool_call_output" {call_id, output},
    "reasoning" (never sighted, never retained).
    An output is a string or {"content_items": [{"text": ...}]}.
  - Shell work arrives as function_call "exec_command".  As with every
    harness bylines reads, shell commands are not a writing channel:
    their outputs are sighted as external, and files created through
    the shell do not count as authored.
  - apply_patch IS Codex's structured writing tool, so its payload is
    treated like write/edit calls: "*** Add File:" becomes a write of
    the '+' lines, each "@@" hunk of an "*** Update File:" section
    becomes an edit (context+removed -> context+added).  "*** Delete
    File:" has no replay equivalent and is skipped - coverage only
    concerns files that exist.  Patch paths are relative to the
    session's cwd (from session_meta) unless absolute.
  - A patch call counts as failed when its output reports failure
    ("Failed to apply patch ..." and friends); failed patches are not
    applied, mirroring the other adapters' success mapping.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..events import Event, parse_ts


def _output_text(output) -> str:
    if isinstance(output, str):
        return output
    if isinstance(output, dict):
        items = output.get("content_items")
        if isinstance(items, list):
            return "\n".join(str(it.get("text", "")) for it in items
                             if isinstance(it, dict))
        if isinstance(output.get("text"), str):
            return output["text"]
    if isinstance(output, list):
        return "\n".join(str(it.get("text", "")) for it in output
                         if isinstance(it, dict))
    return ""


def _patch_failed(output_text: str) -> bool:
    head = output_text.strip().lower()[:200]
    return head.startswith(("failed", "error")) or \
        "failed to apply patch" in head


def _resolve(path: str, cwd: str) -> str:
    if path.startswith(("/", "~")) or not cwd:
        return path
    return cwd.rstrip("/") + "/" + path


def _emit_patch(patch: str, cwd: str, ts, session_id: str, ok: bool,
                events: list[Event]) -> bool:
    made = False
    section: str | None = None      # "add" | "update" | other
    fpath: str | None = None
    add_lines: list[str] = []
    hunk_old: list[str] | None = None
    hunk_new: list[str] | None = None

    def flush_hunk() -> None:
        nonlocal hunk_old, hunk_new, made
        if section == "update" and fpath and hunk_old is not None:
            events.append(Event(
                ts=ts, session_id=session_id, kind="edit", path=fpath,
                old="\n".join(hunk_old), new="\n".join(hunk_new or []),
                ok=ok))
            made = True
        hunk_old = hunk_new = None

    def flush_add() -> None:
        nonlocal add_lines, made
        if section == "add" and fpath and add_lines:
            content = "\n".join(add_lines) + "\n"
            events.append(Event(
                ts=ts, session_id=session_id, kind="write", path=fpath,
                content=content, ok=ok))
            made = True
        add_lines = []

    for line in patch.splitlines():
        if line.startswith("*** Add File:"):
            flush_hunk(); flush_add()
            section, fpath = "add", _resolve(
                line[len("*** Add File:"):].strip(), cwd)
        elif line.startswith("*** Update File:"):
            flush_hunk(); flush_add()
            section, fpath = "update", _resolve(
                line[len("*** Update File:"):].strip(), cwd)
        elif line.startswith("*** Delete File:") or \
                line.startswith("*** Move to:"):
            flush_hunk(); flush_add()
            section, fpath = "other", None
        elif line.startswith("*** "):
            continue                    # Begin/End Patch, End of File
        elif section == "add":
            if line.startswith("+"):
                add_lines.append(line[1:])
        elif section == "update":
            if line.startswith("@@"):
                flush_hunk()
                hunk_old, hunk_new = [], []
            elif hunk_old is not None:
                if line.startswith(" "):
                    hunk_old.append(line[1:]); hunk_new.append(line[1:])
                elif line.startswith("-"):
                    hunk_old.append(line[1:])
                elif line.startswith("+"):
                    hunk_new.append(line[1:])
    flush_hunk(); flush_add()
    return made


def _patch_text(payload: dict) -> str | None:
    """Extract the patch text from a function_call/custom_tool_call."""
    raw = payload.get("input")
    if isinstance(raw, str) and "*** " in raw:
        return raw
    args = payload.get("arguments")
    if isinstance(args, str):
        if "*** Begin Patch" in args or "*** Add File:" in args:
            return args
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return None
    if isinstance(args, dict):
        for key in ("input", "patch"):
            if isinstance(args.get(key), str):
                return args[key]
    return None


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

    session_id = path.stem
    cwd = ""
    for rec in records:
        if rec.get("type") == "session_meta":
            payload = rec.get("payload")
            if isinstance(payload, dict):
                if payload.get("id"):
                    session_id = str(payload["id"])
                if payload.get("cwd"):
                    cwd = str(payload["cwd"])
            break

    # Pass 1: call_id -> output text, from *_output response items.
    outputs: dict[str, str] = {}
    for rec in records:
        if rec.get("type") != "response_item":
            continue
        payload = rec.get("payload")
        if not isinstance(payload, dict):
            continue
        if payload.get("type") in ("function_call_output",
                                   "custom_tool_call_output"):
            outputs[str(payload.get("call_id"))] = _output_text(
                payload.get("output"))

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
        rtype = rec.get("type")
        payload = rec.get("payload")
        emitted = False

        if rtype == "response_item" and isinstance(payload, dict):
            ptype = payload.get("type")
            if ptype == "message":
                content = payload.get("content")
                if isinstance(content, list):
                    text = "\n".join(
                        str(b.get("text", "")) for b in content
                        if isinstance(b, dict)
                        and b.get("type") in ("input_text", "output_text"))
                    if text:
                        events.append(Event(ts=ts, session_id=session_id,
                                            kind="meta", text=text))
                        emitted = True
            elif ptype in ("function_call", "custom_tool_call"):
                if payload.get("name") == "apply_patch":
                    patch = _patch_text(payload)
                    if patch:
                        out = outputs.get(str(payload.get("call_id")), "")
                        emitted = _emit_patch(
                            patch, cwd, ts, session_id,
                            not _patch_failed(out), events) or emitted
            elif ptype in ("function_call_output",
                           "custom_tool_call_output"):
                events.append(Event(
                    ts=ts, session_id=session_id, kind="visible",
                    text=outputs.get(str(payload.get("call_id")), "")))
                emitted = True
        elif rtype == "event_msg" and isinstance(payload, dict):
            if payload.get("type") in ("user_message", "agent_message"):
                text = payload.get("message")
                if isinstance(text, str) and text:
                    events.append(Event(ts=ts, session_id=session_id,
                                        kind="meta", text=text))
                    emitted = True
        if not emitted:
            events.append(Event(ts=ts, session_id=session_id, kind="meta"))
    return events
