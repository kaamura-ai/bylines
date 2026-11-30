"""Claude Code adapter: sessions in the ~/.claude/projects JSONL format."""

import json
from pathlib import Path

from bylines.adapters import claude_code
from bylines.cli import main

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
APP_PATH = "/home/dev/demo/app.py"


def _rec(type_, ts, content):
    role = "assistant" if type_ == "assistant" else "user"
    return json.dumps({
        "type": type_, "timestamp": ts, "sessionId": "s1",
        "cwd": "/home/dev/demo", "uuid": "u",
        "message": {"role": role, "content": content},
    })


def _prompt(ts, text="demo の app.py を作って"):
    return _rec("user", ts, [{"type": "text", "text": text}])


def _tool_use(ts, call_id, name, inp):
    return _rec("assistant", ts, [
        {"type": "tool_use", "id": call_id, "name": name, "input": inp}])


def _tool_result(ts, call_id, text, is_error=False):
    return _rec("user", ts, [
        {"type": "tool_result", "tool_use_id": call_id,
         "is_error": is_error, "content": text}])


def _setup(tmp_path: Path, rows: list[str]):
    repo = tmp_path / "demo"
    repo.mkdir()
    (repo / "app.py").write_text(APP)
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    (sessions / "s1.jsonl").write_text("\n".join(rows) + "\n")
    policy = tmp_path / "policy.toml"
    policy.write_text(POLICY)
    out = tmp_path / "report.json"
    code = main(["verify", "--repo", str(repo), "--sessions", str(sessions),
                 "--harness", "claude-code", "--policy", str(policy),
                 "--out", str(out)])
    return code, json.loads(out.read_text())


def test_claude_code_genuine_session_passes(tmp_path):
    rows = [
        _prompt("2026-12-02T09:59:00+00:00"),
        _tool_use("2026-12-02T10:00:00+00:00", "t1", "Write",
                  {"file_path": APP_PATH, "content": APP}),
        _tool_result("2026-12-02T10:00:01+00:00", "t1",
                     "File created successfully at: " + APP_PATH),
        _tool_use("2026-12-02T10:05:00+00:00", "t2", "Edit",
                  {"file_path": APP_PATH, "old_string": "hello",
                   "new_string": "hello"}),
        _tool_result("2026-12-02T10:05:01+00:00", "t2",
                     "The file has been updated successfully."),
    ]
    code, report = _setup(tmp_path, rows)
    assert code == 0
    assert report["checks"]["reproduces"]["status"] == "pass"
    assert report["checks"]["revised"]["status"] == "pass"


def test_claude_code_failed_write_is_not_applied(tmp_path):
    rows = [
        _prompt("2026-12-02T09:59:00+00:00"),
        _tool_use("2026-12-02T10:00:00+00:00", "t1", "Write",
                  {"file_path": APP_PATH, "content": APP}),
        _tool_result("2026-12-02T10:00:01+00:00", "t1",
                     "Error: permission denied", is_error=True),
    ]
    code, report = _setup(tmp_path, rows)
    assert code == 1
    assert report["checks"]["coverage"]["status"] == "fail"


def test_claude_code_read_before_write_marks_external(tmp_path):
    rows = [
        _prompt("2026-12-02T09:59:00+00:00"),
        _tool_use("2026-12-02T09:59:30+00:00", "t0", "Read",
                  {"file_path": "/tmp/downloaded.py"}),
        _tool_result("2026-12-02T09:59:31+00:00", "t0", APP),
        _tool_use("2026-12-02T10:00:00+00:00", "t1", "Write",
                  {"file_path": APP_PATH, "content": APP}),
        _tool_result("2026-12-02T10:00:01+00:00", "t1",
                     "File created successfully at: " + APP_PATH),
    ]
    code, report = _setup(tmp_path, rows)
    assert code == 1
    assert report["checks"]["reproduces"]["status"] == "fail"
    assert report["checks"]["reproduces"]["authored_pct"] == 0.0


def test_multiedit_emits_one_event_per_edit(tmp_path):
    session = tmp_path / "s.jsonl"
    rows = [
        _tool_use("2026-12-02T10:00:00+00:00", "t1", "MultiEdit",
                  {"file_path": APP_PATH,
                   "edits": [{"old_string": "a", "new_string": "b"},
                             {"old_string": "c", "new_string": "d"}]}),
    ]
    session.write_text("\n".join(rows) + "\n")
    events = claude_code.load_file(session)
    edits = [e for e in events if e.kind == "edit"]
    assert len(edits) == 2
    assert {e.old for e in edits} == {"a", "c"}
