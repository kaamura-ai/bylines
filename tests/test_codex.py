"""Codex adapter: rollout JSONL from ~/.codex/sessions (0.88-0.158)."""

import json
from pathlib import Path

from bylines.adapters import codex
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
FINAL = "import os\n\n\ndef main():\n    print('hello world')\n"

ADD_PATCH = (
    "*** Begin Patch\n"
    "*** Add File: app.py\n"
    "+import os\n"
    "+\n"
    "+\n"
    "+def main():\n"
    "+    print('hello')\n"
    "*** End Patch"
)
UPDATE_PATCH = (
    "*** Begin Patch\n"
    "*** Update File: app.py\n"
    "@@\n"
    " def main():\n"
    "-    print('hello')\n"
    "+    print('hello world')\n"
    "*** End Patch"
)


def _line(ts, type_, payload):
    return json.dumps({"timestamp": ts, "type": type_, "payload": payload})


def _meta(ts):
    return _line(ts, "session_meta", {
        "id": "s1", "cwd": "/home/dev/demo",
        "cli_version": "0.150.0", "originator": "codex_exec"})


def _msg(ts, text):
    return _line(ts, "response_item", {
        "type": "message", "role": "user",
        "content": [{"type": "input_text", "text": text}]})


def _patch_call(ts, call_id, patch):
    return _line(ts, "response_item", {
        "type": "custom_tool_call", "name": "apply_patch",
        "input": patch, "call_id": call_id})


def _patch_out(ts, call_id, text):
    return _line(ts, "response_item", {
        "type": "custom_tool_call_output", "call_id": call_id,
        "output": text})


def _func_call(ts, call_id, name, args):
    return _line(ts, "response_item", {
        "type": "function_call", "name": name,
        "arguments": json.dumps(args), "call_id": call_id})


def _func_out(ts, call_id, text):
    return _line(ts, "response_item", {
        "type": "function_call_output", "call_id": call_id,
        "output": text})


def _setup(tmp_path: Path, rows: list[str], final: str = FINAL):
    repo = tmp_path / "demo"
    repo.mkdir()
    (repo / "app.py").write_text(final)
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    name = "rollout-2026-12-02T09-59-00-s1.jsonl"
    (sessions / name).write_text("\n".join(rows) + "\n")
    policy = tmp_path / "policy.toml"
    policy.write_text(POLICY)
    out = tmp_path / "report.json"
    code = main(["verify", "--repo", str(repo), "--sessions", str(sessions),
                 "--harness", "codex", "--policy", str(policy),
                 "--out", str(out)])
    return code, json.loads(out.read_text())


def test_codex_genuine_session_passes(tmp_path):
    rows = [
        _meta("2026-12-02T09:59:00+00:00"),
        _msg("2026-12-02T09:59:05+00:00", "demo の app.py を作って"),
        _patch_call("2026-12-02T10:00:00+00:00", "c1", ADD_PATCH),
        _patch_out("2026-12-02T10:00:01+00:00", "c1",
                   "Success. Updated the following files:\nA app.py"),
        _patch_call("2026-12-02T10:05:00+00:00", "c2", UPDATE_PATCH),
        _patch_out("2026-12-02T10:05:01+00:00", "c2",
                   "Success. Updated the following files:\nM app.py"),
    ]
    code, report = _setup(tmp_path, rows)
    assert code == 0
    assert report["checks"]["reproduces"]["status"] == "pass"
    assert report["checks"]["reproduces"]["authored_pct"] == 1.0
    assert report["checks"]["revised"]["status"] == "pass"


def test_codex_shell_output_before_patch_marks_external(tmp_path):
    rows = [
        _meta("2026-12-02T09:59:00+00:00"),
        _msg("2026-12-02T09:59:05+00:00", "demo の app.py を作って"),
        _func_call("2026-12-02T09:59:30+00:00", "c0", "exec_command",
                   {"cmd": "cat /tmp/downloaded.py"}),
        _func_out("2026-12-02T09:59:31+00:00", "c0", APP),
        _patch_call("2026-12-02T10:00:00+00:00", "c1", ADD_PATCH),
        _patch_out("2026-12-02T10:00:01+00:00", "c1",
                   "Success. Updated the following files:\nA app.py"),
    ]
    code, report = _setup(tmp_path, rows, final=APP)
    assert code == 1
    assert report["checks"]["reproduces"]["status"] == "fail"
    assert report["checks"]["reproduces"]["authored_pct"] == 0.0


def test_codex_failed_patch_is_not_applied(tmp_path):
    rows = [
        _meta("2026-12-02T09:59:00+00:00"),
        _msg("2026-12-02T09:59:05+00:00", "demo の app.py を作って"),
        _patch_call("2026-12-02T10:00:00+00:00", "c1", ADD_PATCH),
        _patch_out("2026-12-02T10:00:01+00:00", "c1",
                   "Failed to apply patch: could not write app.py"),
    ]
    code, report = _setup(tmp_path, rows, final=APP)
    assert code == 1
    assert report["checks"]["coverage"]["status"] == "fail"


def test_patch_parser_hunks_and_deletes(tmp_path):
    patch = (
        "*** Begin Patch\n"
        "*** Update File: app.py\n"
        "@@\n"
        " a\n"
        "-b\n"
        "+c\n"
        "@@\n"
        " d\n"
        "-e\n"
        "+f\n"
        "*** Delete File: gone.py\n"
        "*** End Patch"
    )
    session = tmp_path / "rollout-x.jsonl"
    session.write_text("\n".join([
        _meta("2026-12-02T09:59:00+00:00"),
        _patch_call("2026-12-02T10:00:00+00:00", "c1", patch),
        _patch_out("2026-12-02T10:00:01+00:00", "c1",
                   "Success. Updated the following files:\nM app.py"),
    ]) + "\n")
    events = codex.load_file(session)
    edits = [e for e in events if e.kind == "edit"]
    assert len(edits) == 2
    assert edits[0].old == "a\nb" and edits[0].new == "a\nc"
    assert edits[1].old == "d\ne" and edits[1].new == "d\nf"
    assert all(e.path == "/home/dev/demo/app.py" for e in edits)
    assert not [e for e in events if e.kind == "write"]
