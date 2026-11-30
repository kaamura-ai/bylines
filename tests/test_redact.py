"""Redaction: secrets leave, verdicts stay."""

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
SECRET_PROMPT = "SECRET_PROMPT_TOKEN"
SECRET_OUTPUT = "SECRET_OUTPUT_TOKEN hunter2"


def _rec(ts, item):
    return json.dumps({"type": "item", "created_at": ts, "item": item})


def _session(rows):
    header = json.dumps({"type": "session_header", "session_id": "s1",
                         "created_at": "2026-12-02T09:58:00+00:00"})
    return "\n".join([header, *rows]) + "\n"


def _msg(ts, text):
    return _rec(ts, {"type": "message", "role": "user", "text": text})


def _write_call(call_id, content, ts):
    return _rec(ts, {"type": "function_call", "name": "write",
                     "call_id": call_id,
                     "arguments": json.dumps(
                         {"path": "~/work/demo/app.py", "content": content})})


def _output(call_id, text, ts):
    return _rec(ts, {"type": "function_call_output", "call_id": call_id,
                     "output": text, "success": True})


def _prepare(tmp_path: Path, rows: list[str]):
    repo = tmp_path / "demo"
    repo.mkdir()
    (repo / "app.py").write_text(APP)
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    (sessions / "s1.jsonl").write_text(_session(rows))
    policy = tmp_path / "policy.toml"
    policy.write_text(POLICY)
    redacted = tmp_path / "redacted"
    assert main(["redact", "--sessions", str(sessions), "--harness", "muse",
                 "--anchor", "demo", "--out", str(redacted)]) == 0
    return repo, policy, redacted


def _verify(tmp_path: Path, repo, policy, sessions_dir, harness):
    out = tmp_path / f"report-{harness}.json"
    code = main(["verify", "--repo", str(repo), "--sessions",
                 str(sessions_dir), "--harness", harness,
                 "--policy", str(policy), "--out", str(out)])
    return code, json.loads(out.read_text())


def test_redaction_strips_secrets_but_keeps_verdict(tmp_path):
    rows = [
        _msg("2026-12-02T09:59:00+00:00",
             f"demo を作って。合言葉は {SECRET_PROMPT}"),
        _write_call("c1", APP, "2026-12-02T10:00:00+00:00"),
        _output("c1", f"wrote app.py; env dump: {SECRET_OUTPUT}",
                "2026-12-02T10:00:01+00:00"),
        _rec("2026-12-02T10:05:00+00:00",
             {"type": "function_call", "name": "edit", "call_id": "c2",
              "arguments": json.dumps({"path": "~/work/demo/app.py",
                                       "old_text": "hello",
                                       "new_text": "hello"})}),
        _output("c2", "edited", "2026-12-02T10:05:01+00:00"),
    ]
    repo, policy, redacted = _prepare(tmp_path, rows)
    blob = (redacted / "s1.events.jsonl").read_text()
    assert SECRET_PROMPT not in blob
    assert "hunter2" not in blob
    assert "def main():" in blob  # write payloads are kept by design

    code, report = _verify(tmp_path, repo, policy, redacted, "events")
    assert code == 0
    assert report["checks"]["reproduces"]["status"] == "pass"
    assert report["checks"]["revised"]["status"] == "pass"


def test_redacted_paste_still_fails(tmp_path):
    rows = [
        _msg("2026-12-02T09:59:00+00:00", "demo の app.py を用意して"),
        _output("c0", APP, "2026-12-02T09:59:30+00:00"),
        _write_call("c1", APP, "2026-12-02T10:00:00+00:00"),
        _output("c1", "wrote app.py", "2026-12-02T10:00:01+00:00"),
    ]
    repo, policy, redacted = _prepare(tmp_path, rows)
    code, report = _verify(tmp_path, repo, policy, redacted, "events")
    assert code == 1
    assert report["checks"]["reproduces"]["status"] == "fail"
    assert report["checks"]["reproduces"]["authored_pct"] == 0.0


def test_path_prefix_drops_other_projects_payloads(tmp_path):
    rows = [
        _msg("2026-12-02T09:59:00+00:00", "demo と private を作って"),
        _write_call("c1", APP, "2026-12-02T10:00:00+00:00"),
        _output("c1", "wrote app.py", "2026-12-02T10:00:01+00:00"),
        _rec("2026-12-02T10:10:00+00:00",
             {"type": "function_call", "name": "write", "call_id": "c9",
              "arguments": json.dumps(
                  {"path": "~/work/private/secret.py",
                   "content": "TOP_SECRET_PAYLOAD = 1\n"})}),
        _output("c9", "wrote secret.py", "2026-12-02T10:10:01+00:00"),
    ]
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    (sessions / "s1.jsonl").write_text(_session(rows))
    redacted = tmp_path / "redacted"
    assert main(["redact", "--sessions", str(sessions), "--harness", "muse",
                 "--anchor", "demo", "--path-prefix", "~/work/demo",
                 "--out", str(redacted)]) == 0
    blob = (redacted / "s1.events.jsonl").read_text()
    assert "def main():" in blob
    assert "TOP_SECRET_PAYLOAD" not in blob
    assert "secret.py" not in blob
