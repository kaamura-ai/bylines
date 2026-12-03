"""Gemini CLI adapter: session JSONL from ~/.gemini/tmp/<project>/chats.

Fixture shapes follow ChatRecordingService's recorder format
(chatRecordingTypes.ts, cross-checked against agent-top-core's
gemini.rs on the 0.58.0 recorder and real-file write-ups): a metadata
header line, message lines {id, timestamp, type, content} with
GenAI parts, and gemini messages carrying toolCalls[] entries
{id, name, args, result, status, timestamp} whose result parts wrap
functionResponse payloads.
"""

import json
from pathlib import Path

from bylines.adapters import gemini

APP = "import os\n\n\ndef main():\n    print('hello')\n"
SNIPPET = "def main():\n    print('hello world')\n"
WRITE_OK = "Successfully created and wrote to new file: /home/dev/demo/app.py."
EDIT_OK = "Successfully modified file: /home/dev/demo/app.py (1 replacements)."


def _header(ts="2026-12-02T09:59:00.000Z", session_id="sess-gemini-1"):
    return json.dumps({
        "sessionId": session_id, "projectHash": "a" * 64,
        "startTime": ts, "lastUpdated": ts, "kind": "main"})


def _user(ts, mid, text):
    return json.dumps({
        "id": mid, "timestamp": ts, "type": "user",
        "content": [{"text": text}]})


def _tool_result_user(ts, mid, call_id, name, output):
    return json.dumps({
        "id": mid, "timestamp": ts, "type": "user",
        "content": [{"functionResponse": {
            "id": call_id, "name": name,
            "response": {"output": output}}}]})


def _call(call_id, name, args, ts, output=None, status="success",
          error=None):
    response = {"error": error} if error is not None else \
        {"output": output or ""}
    return {
        "id": call_id, "name": name, "args": args,
        "result": [{"functionResponse": {
            "id": call_id, "name": name, "response": response}}],
        "status": status, "timestamp": ts,
        "displayName": name, "description": ""}


def _gemini(ts, mid, calls=None, text=None, thoughts=None):
    rec = {"id": mid, "timestamp": ts, "type": "gemini",
           "content": [{"text": text}] if text else [],
           "model": "gemini-2.5-pro",
           "tokens": {"input": 10, "output": 5, "cached": 0,
                      "thoughts": 2, "tool": 0, "total": 17}}
    if calls is not None:
        rec["toolCalls"] = calls
    if thoughts is not None:
        rec["thoughts"] = thoughts
    return json.dumps(rec)


def _session(tmp_path: Path, rows: list[str],
             name="session-2026-12-02T09-59-abcd1234.jsonl") -> Path:
    path = tmp_path / name
    path.write_text("\n".join(rows) + "\n")
    return path


def _genuine_rows():
    read = _call("c0", "read_file",
                 {"file_path": "/home/dev/demo/snippet.py"},
                 "2026-12-02T09:59:31.000Z", output=SNIPPET)
    write = _call("c1", "write_file",
                  {"file_path": "/home/dev/demo/app.py", "content": APP},
                  "2026-12-02T10:00:01.000Z", output=WRITE_OK)
    edit = _call("c2", "replace",
                 {"file_path": "/home/dev/demo/app.py",
                  "instruction": "greet the world",
                  "old_string": "    print('hello')",
                  "new_string": "    print('hello world')"},
                 "2026-12-02T10:05:01.000Z", output=EDIT_OK)
    return [
        _header(),
        json.dumps({"$set": {"lastUpdated": "2026-12-02T09:59:05.000Z"}}),
        _user("2026-12-02T09:59:05.000Z", "u1", "demo の app.py を作って"),
        # A thought part rides on this message; it must not be retained.
        json.dumps({
            "id": "g1", "timestamp": "2026-12-02T09:59:30.000Z",
            "type": "gemini",
            "content": [{"text": "まず既存コードを見ます"},
                        {"text": "THOUGHT_PART_TEXT", "thought": True}],
            "toolCalls": [read]}),
        # The same tool result reaches the model again as a user
        # functionResponse message; it must not be sighted twice.
        _tool_result_user("2026-12-02T09:59:31.000Z", "u2", "c0",
                          "read_file", SNIPPET),
        # g2 is first appended without its tool calls, then re-appended
        # in full once they complete: the write must be emitted once.
        _gemini("2026-12-02T10:00:00.000Z", "g2", calls=None,
                text="ファイルを作ります"),
        _gemini("2026-12-02T10:00:00.000Z", "g2", calls=[write],
                text="ファイルを作ります",
                thoughts=[{"subject": "SECRET_THOUGHT_SUBJECT",
                           "description": "SECRET_THOUGHT_BODY",
                           "timestamp": "2026-12-02T10:00:00.000Z"}]),
        _gemini("2026-12-02T10:05:00.000Z", "g3", calls=[edit],
                text="挨拶を直します"),
    ]


def test_gemini_write_edit_and_visible_events(tmp_path):
    events = gemini.load_file(_session(tmp_path, _genuine_rows()))

    assert {e.session_id for e in events} == {"sess-gemini-1"}

    writes = [e for e in events if e.kind == "write"]
    assert len(writes) == 1
    assert writes[0].path == "/home/dev/demo/app.py"
    assert writes[0].content == APP
    assert writes[0].ok is True

    edits = [e for e in events if e.kind == "edit"]
    assert len(edits) == 1
    assert edits[0].path == "/home/dev/demo/app.py"
    assert edits[0].old == "    print('hello')"
    assert edits[0].new == "    print('hello world')"
    assert edits[0].ok is True

    visible = [e for e in events if e.kind == "visible"]
    texts = [e.text for e in visible]
    assert SNIPPET in texts                    # the read_file sighting
    assert texts.count(SNIPPET) == 1           # not sighted twice
    assert WRITE_OK in texts and EDIT_OK in texts
    # The external sighting precedes the write that reuses its line.
    assert events.index(visible[texts.index(SNIPPET)]) < \
        events.index(writes[0])

    metas = [e for e in events if e.kind == "meta"]
    assert any("app.py" in (e.text or "") for e in metas)


def test_gemini_thoughts_are_never_retained(tmp_path):
    events = gemini.load_file(_session(tmp_path, _genuine_rows()))
    blob = "\n".join(
        part for e in events
        for part in (e.text or "", e.content or "", e.old or "",
                     e.new or ""))
    assert "SECRET_THOUGHT" not in blob
    assert "THOUGHT_PART_TEXT" not in blob


def test_gemini_failed_write_is_not_ok(tmp_path):
    rows = [
        _header(session_id="sess-gemini-2"),
        _user("2026-12-02T09:59:05.000Z", "u1", "app.py を作って"),
        _gemini("2026-12-02T10:00:00.000Z", "g1", calls=[
            _call("c1", "write_file",
                  {"file_path": "/home/dev/demo/app.py", "content": APP},
                  "2026-12-02T10:00:01.000Z", status="error",
                  error="permission denied")]),
    ]
    events = gemini.load_file(_session(tmp_path, rows))
    writes = [e for e in events if e.kind == "write"]
    assert len(writes) == 1
    assert writes[0].ok is False
    assert any("permission denied" in (e.text or "")
               for e in events if e.kind == "visible")


def test_gemini_replace_with_empty_old_string_creates_file(tmp_path):
    rows = [
        _header(session_id="sess-gemini-3"),
        _gemini("2026-12-02T10:00:00.000Z", "g1", calls=[
            _call("c1", "replace",
                  {"file_path": "/home/dev/demo/new.py",
                   "instruction": "create",
                   "old_string": "", "new_string": "x = 1\n"},
                  "2026-12-02T10:00:01.000Z", output=EDIT_OK)]),
    ]
    events = gemini.load_file(_session(tmp_path, rows))
    writes = [e for e in events if e.kind == "write"]
    assert len(writes) == 1
    assert writes[0].path == "/home/dev/demo/new.py"
    assert writes[0].content == "x = 1\n"
    assert not [e for e in events if e.kind == "edit"]


def test_gemini_rewound_write_disappears(tmp_path):
    rows = [
        _header(session_id="sess-gemini-4"),
        _user("2026-12-02T09:59:05.000Z", "u1", "app.py を作って"),
        _gemini("2026-12-02T10:00:00.000Z", "g1", calls=[
            _call("c1", "write_file",
                  {"file_path": "/home/dev/demo/app.py", "content": APP},
                  "2026-12-02T10:00:01.000Z", output=WRITE_OK)]),
        json.dumps({"$rewindTo": "g1"}),
    ]
    events = gemini.load_file(_session(tmp_path, rows))
    assert not [e for e in events if e.kind in ("write", "edit")]
