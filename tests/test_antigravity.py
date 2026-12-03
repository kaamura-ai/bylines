"""Antigravity CLI adapter: brain/<uuid>/.system_generated/logs.

Fixture shapes follow the 2026-12-03 spike addendum: plaintext
transcript_full.jsonl steps {step_index, source, type, status,
created_at, tool_calls}, PLANNER_RESPONSE steps carrying
write_to_file calls whose args are double-encoded JSON strings
(CodeContent / TargetFile), and replace_file_content edits addressed
by line range (StartLine / EndLine / ReplacementContent).
"""

import json
from pathlib import Path

from bylines.adapters import antigravity
from bylines.cli import main

APP_PATH = "/home/dev/demo/app.py"
V1 = "line one\nline two\nline three\n"
V2 = "line one\nline TWO\nline three\n"


def _step(idx, ts, calls=None, source="MODEL", typ="PLANNER_RESPONSE",
          **kw):
    rec = {"step_index": idx, "source": source, "type": typ,
           "status": "DONE", "created_at": ts}
    if calls:
        rec["tool_calls"] = calls
    rec.update(kw)
    return rec


def _write_call(content, path=APP_PATH):
    # Args values are double-encoded JSON strings in real transcripts.
    return {"name": "write_to_file",
            "args": {"CodeContent": json.dumps(content),
                     "TargetFile": json.dumps(path),
                     "Overwrite": True}}


def _session(tmp_path: Path, steps: list[dict]) -> Path:
    logs = tmp_path / "brain" / "uuid-1234" / ".system_generated" \
        / "logs"
    logs.mkdir(parents=True)
    f = logs / "transcript_full.jsonl"
    f.write_text("\n".join(json.dumps(s) for s in steps) + "\n")
    return f


def test_write_and_line_range_edit_end_to_end(tmp_path):
    steps = [
        _step(2, "2026-12-02T10:01:00Z", calls=[{
            "name": "replace_file_content",
            "args": {"TargetFile": json.dumps(APP_PATH),
                     "StartLine": 2, "EndLine": 2,
                     "ReplacementContent": "line TWO"}}]),
        _step(1, "2026-12-02T10:00:00Z", calls=[_write_call(V1)]),
        _step(0, "2026-12-02T09:59:00Z", source="USER_EXPLICIT",
              typ="USER_INPUT", content="make the file"),
    ]
    f = _session(tmp_path, steps)   # deliberately out of step order
    events = antigravity.load_file(f)
    writes = [e for e in events if e.kind == "write"]
    edits = [e for e in events if e.kind == "edit"]
    assert len(writes) == 1 and writes[0].content == V1
    assert writes[0].session_id == "uuid-1234"
    assert len(edits) == 1
    assert edits[0].old == "line two" and edits[0].new == "line TWO"

    repo = tmp_path / "demo"
    repo.mkdir()
    (repo / "app.py").write_text(V2)
    policy = tmp_path / "policy.toml"
    policy.write_text(
        "[window]\nopens = \"2026-12-02T00:00:00Z\"\n"
        "closes = \"2026-12-03T00:00:00Z\"\n"
        "[counted]\ninclude = [\"**/*.py\"]\n"
        "[coverage]\nunexplained = \"fail\"\n")
    out = tmp_path / "report.json"
    rc = main(["verify", "--repo", str(repo), "--sessions", str(f),
               "--harness", "antigravity", "--policy", str(policy),
               "--out", str(out)])
    assert rc == 0
    assert json.loads(out.read_text())["verdict"] == "pass"


def test_live_1520_write_file_and_edit_file_shapes(tmp_path):
    # Validated against a real agy 1.5.20 session on 2026-12-04:
    # write_file carries {Path, Content}; the edit tool is edit_file
    # with {Path, Target (old), Replacement (new)} - a string replace,
    # not a line range.
    hello = "/tmp/demo/hello.txt"
    steps = [
        _step(0, "2026-12-04T01:10:00Z", source="USER_EXPLICIT",
              typ="USER_INPUT", content="make hello.txt"),
        _step(1, "2026-12-04T01:10:05Z", calls=[{
            "name": "write_file",
            "args": {"Path": hello,
                     "Content": "first line\nsecond line\nthird line\n"}}]),
        _step(3, "2026-12-04T01:10:20Z", calls=[{
            "name": "edit_file",
            "args": {"Path": hello, "Target": "second line",
                     "Replacement": "SECOND LINE"}}]),
    ]
    f = _session(tmp_path, steps)
    events = antigravity.load_file(f)
    writes = [e for e in events if e.kind == "write"]
    edits = [e for e in events if e.kind == "edit"]
    assert len(writes) == 1 and writes[0].path == hello
    assert writes[0].content == "first line\nsecond line\nthird line\n"
    assert len(edits) == 1 and edits[0].path == hello
    assert edits[0].old == "second line"
    assert edits[0].new == "SECOND LINE"


def test_edit_to_never_written_file_is_sighted_not_applied(tmp_path):
    steps = [
        _step(1, "2026-12-02T10:00:00Z", calls=[{
            "name": "replace_file_content",
            "args": {"TargetFile": APP_PATH, "StartLine": 1,
                     "EndLine": 1, "ReplacementContent": "brand new"}}]),
    ]
    events = antigravity.load_file(_session(tmp_path, steps))
    assert not [e for e in events if e.kind == "edit"]
    visible = [e for e in events if e.kind == "visible"]
    assert any("brand new" in (e.text or "") for e in visible)


def test_malformed_step_index_never_crashes(tmp_path):
    # Found by the 2026-12-04 fuzz pass: a mixed-type sort key
    # crashed load_file when step_index was a string or a list.
    steps = [
        {"step_index": "abc", "source": "MODEL", "type": "X",
         "created_at": "2026-12-02T10:00:00Z"},
        {"step_index": [1, 2], "source": "MODEL", "type": "X",
         "created_at": "2026-12-02T10:00:01Z"},
        _step(1, "2026-12-02T10:00:02Z", calls=[_write_call(V1)]),
    ]
    events = antigravity.load_file(_session(tmp_path, steps))
    assert [e for e in events if e.kind == "write"]


def test_error_on_next_step_marks_call_not_ok(tmp_path):
    steps = [
        _step(1, "2026-12-02T10:00:00Z", calls=[_write_call(V1)]),
        _step(2, "2026-12-02T10:00:05Z", typ="CODE_ACTION",
              error="permission denied"),
    ]
    events = antigravity.load_file(_session(tmp_path, steps))
    writes = [e for e in events if e.kind == "write"]
    assert len(writes) == 1 and writes[0].ok is False
