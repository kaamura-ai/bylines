"""Hash-chain anchoring: a redacted bundle must be unchanged since redaction."""

import json
from pathlib import Path

from bylines.chain import anchor_file, chain_head, check_chains, verify_file
from bylines.cli import main
from bylines.events import Event, parse_ts
from bylines.redact import write_redacted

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


def _events():
    return [
        Event(ts=parse_ts("2026-12-02T10:00:00+00:00"), session_id="s1",
              kind="write", path=APP_PATH, content=APP),
        Event(ts=parse_ts("2026-12-02T10:05:00+00:00"), session_id="s1",
              kind="edit", path=APP_PATH, old="hello", new="hello"),
    ]


def _bundle(tmp_path: Path):
    dest = tmp_path / "s1.events.jsonl"
    manifest = write_redacted(_events(), "muse", dest)
    return dest, manifest


def _read_lines(path: Path) -> list[dict]:
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln]


def _write_lines(path: Path, recs: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n"
                            for r in recs))


def test_chain_head_is_deterministic_and_order_sensitive(tmp_path):
    dest, manifest = _bundle(tmp_path)
    recs = _read_lines(dest)
    assert chain_head(recs) == manifest["head"]
    assert chain_head(list(reversed(recs))) != manifest["head"]
    assert manifest["events"] == len(recs)


def test_untouched_bundle_verifies(tmp_path):
    dest, _ = _bundle(tmp_path)
    result = verify_file(dest)
    assert result["status"] == "pass"
    assert result["events"] == 3  # header + write + edit


def test_edited_payload_breaks_chain(tmp_path):
    dest, _ = _bundle(tmp_path)
    recs = _read_lines(dest)
    recs[1]["content"] = APP.replace("hello", "hello2")
    _write_lines(dest, recs)
    result = verify_file(dest)
    assert result["status"] == "fail"
    assert result["mismatch_index"] == 1


def test_deleted_record_breaks_chain(tmp_path):
    dest, _ = _bundle(tmp_path)
    recs = _read_lines(dest)
    del recs[2]
    _write_lines(dest, recs)
    result = verify_file(dest)
    assert result["status"] == "fail"


def test_swapped_records_break_chain(tmp_path):
    dest, _ = _bundle(tmp_path)
    recs = _read_lines(dest)
    recs[1], recs[2] = recs[2], recs[1]
    _write_lines(dest, recs)
    result = verify_file(dest)
    assert result["status"] == "fail"


def test_header_swap_breaks_chain(tmp_path):
    dest, _ = _bundle(tmp_path)
    recs = _read_lines(dest)
    recs[0]["source_harness"] = "codex"
    _write_lines(dest, recs)
    result = verify_file(dest)
    assert result["status"] == "fail"
    assert result["mismatch_index"] == 0


def test_missing_sidecar_is_missing_not_fail(tmp_path):
    dest, _ = _bundle(tmp_path)
    dest.with_name(dest.stem + ".chain.json").unlink()
    assert verify_file(dest)["status"] == "missing"
    assert check_chains([dest])["status"] == "warn"


def _setup_verify(tmp_path: Path):
    repo = tmp_path / "demo"
    repo.mkdir()
    (repo / "app.py").write_text(APP)
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    dest, _ = _bundle(sessions)
    policy = tmp_path / "policy.toml"
    policy.write_text(POLICY)
    out = tmp_path / "report.json"
    code = main(["verify", "--repo", str(repo), "--sessions", str(sessions),
                 "--harness", "events", "--policy", str(policy),
                 "--out", str(out)])
    return code, json.loads(out.read_text()), dest


def test_verify_with_chain_passes(tmp_path):
    code, report, _ = _setup_verify(tmp_path)
    assert code == 0
    assert report["checks"]["chain"]["status"] == "pass"
    assert report["checks"]["reproduces"]["status"] == "pass"


def test_verify_with_tampered_bundle_fails_chain(tmp_path):
    code, _, dest = _setup_verify(tmp_path)
    assert code == 0
    recs = _read_lines(dest)
    recs[1]["content"] = APP.replace("hello", "hello2")
    _write_lines(dest, recs)
    # re-run verify in the same tmp dir via main() directly
    repo = tmp_path / "demo"
    sessions = tmp_path / "sessions"
    policy = tmp_path / "policy.toml"
    out = tmp_path / "report2.json"
    code = main(["verify", "--repo", str(repo), "--sessions", str(sessions),
                 "--harness", "events", "--policy", str(policy),
                 "--out", str(out)])
    report = json.loads(out.read_text())
    assert code == 1
    assert report["checks"]["chain"]["status"] == "fail"


def test_chain_command_anchors_legacy_bundle(tmp_path):
    dest, _ = _bundle(tmp_path)
    dest.with_name(dest.stem + ".chain.json").unlink()
    assert verify_file(dest)["status"] == "missing"
    code = main(["chain", "--sessions", str(dest)])
    assert code == 0
    assert verify_file(dest)["status"] == "pass"


def test_legacy_bundle_without_chain_still_verifies(tmp_path):
    repo = tmp_path / "demo"
    repo.mkdir()
    (repo / "app.py").write_text(APP)
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    dest, _ = _bundle(sessions)
    dest.with_name(dest.stem + ".chain.json").unlink()
    policy = tmp_path / "policy.toml"
    policy.write_text(POLICY)
    out = tmp_path / "report.json"
    code = main(["verify", "--repo", str(repo), "--sessions", str(sessions),
                 "--harness", "events", "--policy", str(policy),
                 "--out", str(out)])
    report = json.loads(out.read_text())
    assert code == 0
    assert report["checks"]["chain"]["status"] == "warn"
