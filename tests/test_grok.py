"""Grok Build adapter: ACP updates.jsonl from ~/.grok/sessions (1.0.92).

The fixture envelope (method session/update, toolCallId, rawInput /
rawOutput, epoch timestamps) is taken from real local sessions; the
write / search_replace argument shapes are taken from the session's
own tool_definitions.json.  A live write-bearing session was captured
on 2026-12-04 (see test_grok_live_search_replace_creation_and_edit):
Grok created the file through search_replace with an empty
old_string, which the adapter replays as a write.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from bylines.adapters import grok
from bylines.cli import main
from bylines.replay import replay

POLICY = """
[window]
opens = "2026-12-02T00:00:00Z"
closes = "2026-12-03T00:00:00Z"
[counted]
include = ["**/*.py"]
[coverage]
unexplained = "fail"
"""

APP = "import os\n\n\ndef main():\n    print('hello')\n"
FINAL = "import os\n\n\ndef main():\n    print('hello world')\n"
SID = "01a20000-0000-7000-8000-000000000001"


def _epoch(iso: str) -> int:
    return int(datetime.fromisoformat(iso).timestamp())


def _upd(iso, update):
    return json.dumps({
        "timestamp": _epoch(iso),
        "timestamp_us": _epoch(iso) * 1_000_000,
        "method": "session/update",
        "params": {"sessionId": SID, "update": update},
    })


def _msg(iso, text, who="user_message_chunk"):
    return _upd(iso, {"sessionUpdate": who,
                      "content": {"type": "text", "text": text}})


def _call(iso, call_id, kind, raw_input, title=""):
    return _upd(iso, {"sessionUpdate": "tool_call", "toolCallId": call_id,
                      "title": title, "kind": kind, "status": "in_progress",
                      "rawInput": raw_input})


def _done(iso, call_id, status="completed", raw_output=None):
    upd = {"sessionUpdate": "tool_call_update", "toolCallId": call_id,
           "status": status}
    if raw_output is not None:
        upd["rawOutput"] = raw_output
    return _upd(iso, upd)


def _write_session(tmp_path: Path, rows: list[str]) -> Path:
    sess = tmp_path / "sess"
    sess.mkdir()
    f = sess / "updates.jsonl"
    f.write_text("\n".join(rows) + "\n")
    return f


def _setup(tmp_path: Path, rows: list[str], final: str = FINAL):
    repo = tmp_path / "demo"
    repo.mkdir()
    (repo / "app.py").write_text(final)
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    (sessions / "updates.jsonl").write_text("\n".join(rows) + "\n")
    policy = tmp_path / "policy.toml"
    policy.write_text(POLICY)
    out = tmp_path / "report.json"
    code = main(["verify", "--repo", str(repo), "--sessions", str(sessions),
                 "--harness", "grok", "--policy", str(policy),
                 "--out", str(out)])
    return code, json.loads(out.read_text())


WRITE_CALL = {"file_path": "/home/dev/demo/app.py", "content": APP}
EDIT_CALL = {"file_path": "/home/dev/demo/app.py",
             "old_string": "    print('hello')",
             "new_string": "    print('hello world')"}


def test_grok_genuine_session_passes(tmp_path):
    rows = [
        _msg("2026-12-02T09:59:05+00:00", "demo の app.py を作って"),
        _call("2026-12-02T10:00:00+00:00", "c1", "edit", WRITE_CALL),
        _done("2026-12-02T10:00:01+00:00", "c1",
              raw_output="Wrote /home/dev/demo/app.py"),
        _call("2026-12-02T10:05:00+00:00", "c2", "edit", EDIT_CALL),
        _done("2026-12-02T10:05:01+00:00", "c2",
              raw_output="Edited /home/dev/demo/app.py"),
    ]
    code, report = _setup(tmp_path, rows)
    assert code == 0
    assert report["checks"]["reproduces"]["status"] == "pass"
    assert report["checks"]["reproduces"]["authored_pct"] == 1.0


def test_grok_failed_write_is_not_applied(tmp_path):
    rows = [
        _msg("2026-12-02T09:59:05+00:00", "demo の app.py を作って"),
        _call("2026-12-02T10:00:00+00:00", "c1", "edit", WRITE_CALL),
        _done("2026-12-02T10:00:01+00:00", "c1", status="failed",
              raw_output="permission denied"),
    ]
    code, report = _setup(tmp_path, rows, final=APP)
    assert code == 1
    assert report["checks"]["coverage"]["status"] == "fail"


def test_grok_terminal_output_marks_external(tmp_path):
    rows = [
        _msg("2026-12-02T09:59:05+00:00", "demo の app.py を作って"),
        _call("2026-12-02T09:59:30+00:00", "c0", "execute",
              {"command": "cat /tmp/downloaded.py",
               "description": "show downloaded file"}),
        _done("2026-12-02T09:59:31+00:00", "c0", raw_output=APP),
        _call("2026-12-02T10:00:00+00:00", "c1", "edit", WRITE_CALL),
        _done("2026-12-02T10:00:01+00:00", "c1",
              raw_output="Wrote /home/dev/demo/app.py"),
    ]
    code, report = _setup(tmp_path, rows, final=APP)
    assert code == 1
    assert report["checks"]["reproduces"]["authored_pct"] == 0.0


def test_grok_diff_content_and_dispatch(tmp_path):
    rows = [
        _upd("2026-12-02T10:00:00+00:00", {
            "sessionUpdate": "tool_call", "toolCallId": "c9",
            "title": "app.py", "kind": "edit", "status": "in_progress",
            "content": [{"type": "diff", "path": "/home/dev/demo/app.py",
                         "oldText": None, "newText": APP}],
        }),
        _done("2026-12-02T10:00:01+00:00", "c9"),
    ]
    f = _write_session(tmp_path, rows)
    events = grok.load_file(f)
    writes = [e for e in events if e.kind == "write"]
    assert len(writes) == 1
    assert writes[0].content == APP
    assert writes[0].ts == datetime(2026, 12, 2, 10, 0,
                                    tzinfo=timezone.utc)
    # Non-update files in a session directory yield no events.
    other = tmp_path / "chat_history.jsonl"
    other.write_text('{"type": "user", "content": "hi"}\n')
    assert grok.load_file(other) == []


def test_grok_live_search_replace_creation_and_edit(tmp_path):
    # Live shapes captured 2026-12-04 (Grok Build, model grok-4.7):
    # the tool_call carries a plain rawInput and the tool name as its
    # title; the ACP diff rides on tool_call_update records, whose
    # rawInput is variant-wrapped.  The file was created by
    # search_replace with an empty old_string, not by `write`.
    def call(iso, cid, raw):
        return _upd(iso, {"sessionUpdate": "tool_call",
                          "toolCallId": cid, "title": "search_replace",
                          "rawInput": raw})

    def upd(iso, cid, old, new, status=None):
        u = {"sessionUpdate": "tool_call_update", "toolCallId": cid,
             "kind": "edit",
             "content": [{"type": "diff",
                          "path": "/tmp/grok-test/hello.txt",
                          "oldText": old, "newText": new}],
             "rawInput": {"variant": "SearchReplace",
                          "file_path": "/tmp/grok-test/hello.txt",
                          "old_string": old, "new_string": new,
                          "replace_all": False}}
        if status:
            u["status"] = status
        return _upd(iso, u)

    rows = [
        call("2026-12-03T23:42:55+00:00", "c1",
             {"file_path": "/tmp/grok-test/hello.txt", "old_string": "",
              "new_string": "Hello\nWorld\nfrom Grok\n"}),
        upd("2026-12-03T23:42:55+00:00", "c1", "",
            "Hello\nWorld\nfrom Grok\n"),
        upd("2026-12-03T23:42:57+00:00", "c1", "",
            "Hello\nWorld\nfrom Grok\n", "completed"),
        call("2026-12-03T23:42:57+00:00", "c2",
             {"file_path": "/tmp/grok-test/hello.txt",
              "old_string": "World", "new_string": "Brave New World"}),
        upd("2026-12-03T23:42:57+00:00", "c2", "World",
            "Brave New World"),
        upd("2026-12-03T23:42:59+00:00", "c2", "World",
            "Brave New World", "completed"),
    ]
    f = _write_session(tmp_path, rows)
    events = grok.load_file(f)
    writes = [e for e in events if e.kind == "write"]
    edits = [e for e in events if e.kind == "edit"]
    assert len(writes) == 1
    assert writes[0].path == "/tmp/grok-test/hello.txt"
    assert writes[0].content == "Hello\nWorld\nfrom Grok\n"
    assert len(edits) == 1
    assert edits[0].old == "World" and edits[0].new == "Brave New World"
    result = replay(events, "grok-test")
    assert result.states == {
        "hello.txt": "Hello\nBrave New World\nfrom Grok\n"}
    assert result.warnings == []


def test_grok_live_write_tool_shape(tmp_path):
    # Live shapes captured 2026-12-04 (second session): the write
    # tool's tool_call carries title "write" and a plain rawInput
    # {file_path, content}; its updates are variant-wrapped, and
    # the diff's oldText is "" (not null) for a creation.
    rows = [
        _upd("2026-12-03T23:47:00+00:00", {
            "sessionUpdate": "tool_call", "toolCallId": "c1",
            "title": "write",
            "rawInput": {"file_path": "/tmp/grok-test2/notes.txt",
                         "content": "alpha\nbeta\n"}}),
        _upd("2026-12-03T23:47:00+00:00", {
            "sessionUpdate": "tool_call_update", "toolCallId": "c1",
            "kind": "edit",
            "title": "Write `/tmp/grok-test2/notes.txt`",
            "content": [{"type": "diff",
                         "path": "/tmp/grok-test2/notes.txt",
                         "oldText": "", "newText": "alpha\nbeta\n"}],
            "rawInput": {"variant": "Write",
                         "file_path": "/tmp/grok-test2/notes.txt",
                         "content": "alpha\nbeta\n"}}),
        _upd("2026-12-03T23:47:01+00:00", {
            "sessionUpdate": "tool_call_update", "toolCallId": "c1",
            "status": "completed",
            "content": [{"type": "diff",
                         "path": "/tmp/grok-test2/notes.txt",
                         "oldText": "", "newText": "alpha\nbeta\n"}]}),
    ]
    f = _write_session(tmp_path, rows)
    events = grok.load_file(f)
    writes = [e for e in events if e.kind == "write"]
    assert len(writes) == 1
    assert writes[0].content == "alpha\nbeta\n"
    result = replay(events, "grok-test2")
    assert result.states == {"notes.txt": "alpha\nbeta\n"}
    assert result.warnings == []
