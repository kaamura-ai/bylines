"""End-to-end: synthetic Muse sessions through the CLI."""

import json
from pathlib import Path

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


def _rec(ts, item):
    return json.dumps({"type": "item", "created_at": ts, "item": item})


def _session(rows):
    header = json.dumps({"type": "session_header", "session_id": "s1",
                         "created_at": "2026-12-02T09:59:00+00:00"})
    return "\n".join([header, *rows]) + "\n"


def _write_call(call_id, path, content, ts):
    return _rec(ts, {"type": "function_call", "name": "write",
                     "call_id": call_id,
                     "arguments": json.dumps({"path": path,
                                              "content": content})})


def _output(call_id, text, ts):
    return _rec(ts, {"type": "function_call_output", "call_id": call_id,
                     "output": text, "success": True})


def _setup(tmp_path: Path, session_text: str):
    repo = tmp_path / "demo"
    repo.mkdir()
    (repo / "app.py").write_text(APP)
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    (sessions / "s1.jsonl").write_text(session_text)
    policy = tmp_path / "policy.toml"
    policy.write_text(POLICY)
    out = tmp_path / "report.json"
    code = main(["verify", "--repo", str(repo), "--sessions", str(sessions),
                 "--policy", str(policy), "--out", str(out)])
    report = json.loads(out.read_text())
    return code, report


def test_genuine_session_passes(tmp_path):
    rows = [
        _write_call("c1", "~/work/demo/app.py", APP, "2026-12-02T10:00:00+00:00"),
        _output("c1", "wrote app.py", "2026-12-02T10:00:01+00:00"),
        _rec("2026-12-02T10:05:00+00:00",
             {"type": "function_call", "name": "edit", "call_id": "c2",
              "arguments": json.dumps({"path": "~/work/demo/app.py",
                                       "old_text": "hello",
                                       "new_text": "hello"})}),
        _output("c2", "edited app.py", "2026-12-02T10:05:01+00:00"),
    ]
    code, report = _setup(tmp_path, _session(rows))
    assert code == 0
    assert report["checks"]["reproduces"]["status"] == "pass"
    assert report["checks"]["in_window"]["status"] == "pass"
    assert report["checks"]["revised"]["status"] == "pass"


def test_pasted_code_fails_reproduces(tmp_path):
    rows = [
        # The user names the project first (this is where session slicing
        # anchors), then the code surfaces inside a tool output (a paste /
        # download), and only afterwards is "written" by the agent.
        _rec("2026-12-02T09:59:10+00:00",
             {"type": "message", "role": "user",
              "text": "demo の app.py を用意して"}),
        _output("c0", APP, "2026-12-02T09:59:30+00:00"),
        _write_call("c1", "~/work/demo/app.py", APP, "2026-12-02T10:00:00+00:00"),
        _output("c1", "wrote app.py", "2026-12-02T10:00:01+00:00"),
    ]
    code, report = _setup(tmp_path, _session(rows))
    assert code == 1
    assert report["checks"]["reproduces"]["status"] == "fail"
    assert report["checks"]["reproduces"]["authored_pct"] == 0.0


def test_out_of_window_event_fails(tmp_path):
    rows = [
        _write_call("c1", "~/work/demo/app.py", APP, "2026-12-05T10:00:00+00:00"),
        _output("c1", "wrote app.py", "2026-12-05T10:00:01+00:00"),
    ]
    code, report = _setup(tmp_path, _session(rows))
    assert code == 1
    assert report["checks"]["in_window"]["status"] == "fail"
