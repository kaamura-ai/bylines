"""External anchoring: pin a bundle's chain head outside the bundle.

The attack this stops: edit the bundle, then re-chain it.  The new
chain is self-consistent, so the `chain` check passes - but the
published anchor still carries the old head, so the `anchor` check
fails.
"""

import json
from pathlib import Path

from bylines.chain import anchor_file, check_anchors, verify_anchor, \
    write_anchor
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


def test_anchor_record_carries_chain_head(tmp_path):
    dest, manifest = _bundle(tmp_path)
    anchor = write_anchor(dest)
    assert anchor["bylines_anchor"] == 1
    assert anchor["head"] == manifest["head"]
    assert anchor["events"] == manifest["events"]
    assert anchor["bundle"] == dest.name
    assert verify_anchor(dest)["status"] == "pass"


def test_missing_anchor_is_missing_not_fail(tmp_path):
    dest, _ = _bundle(tmp_path)
    assert verify_anchor(dest)["status"] == "missing"
    assert check_anchors([dest])["status"] == "warn"


def test_edited_bundle_breaks_anchor(tmp_path):
    dest, _ = _bundle(tmp_path)
    write_anchor(dest)
    recs = _read_lines(dest)
    recs[1]["content"] = APP.replace("hello", "hello2")
    _write_lines(dest, recs)
    assert verify_anchor(dest)["status"] == "fail"


def test_recreated_bundle_fails_anchor_despite_valid_chain(tmp_path):
    dest, _ = _bundle(tmp_path)
    write_anchor(dest)
    # The re-creation attack: edit the payload, then re-chain it so the
    # bundle's own chain is self-consistent again.
    recs = _read_lines(dest)
    recs[1]["content"] = APP.replace("hello", "hello2")
    _write_lines(dest, recs)
    anchor_file(dest)  # re-chain
    from bylines.chain import verify_file
    assert verify_file(dest)["status"] == "pass"
    assert verify_anchor(dest)["status"] == "fail"
    assert "re-created" in verify_anchor(dest)["reason"]


def test_verify_events_checks_anchor(tmp_path):
    repo = tmp_path / "demo"
    repo.mkdir()
    (repo / "app.py").write_text(APP)
    dest, _ = _bundle(tmp_path)
    write_anchor(dest)
    policy = tmp_path / "policy.toml"
    policy.write_text(POLICY)
    out = tmp_path / "report.json"
    code = main(["verify", "--repo", str(repo), "--sessions", str(dest),
                 "--harness", "events", "--policy", str(policy),
                 "--out", str(out)])
    report = json.loads(out.read_text())
    assert code == 0
    assert report["checks"]["anchor"]["status"] == "pass"
    assert report["checks"]["chain"]["status"] == "pass"

    # The published anchor can live elsewhere: copy it to another
    # directory and point verify at it.
    published = tmp_path / "published"
    published.mkdir()
    anchor_copy = published / "s1.events.anchor.json"
    anchor_copy.write_text((tmp_path / "s1.events.anchor.json").read_text())
    out2 = tmp_path / "report2.json"
    code = main(["verify", "--repo", str(repo), "--sessions", str(dest),
                 "--harness", "events", "--policy", str(policy),
                 "--anchor-file", str(anchor_copy),
                 "--out", str(out2)])
    assert code == 0
    assert json.loads(out2.read_text())["checks"]["anchor"]["status"] \
        == "pass"

    # Now re-create the bundle: verify must fail on the anchor check.
    recs = _read_lines(dest)
    recs[1]["content"] = APP.replace("hello", "hello2")
    _write_lines(dest, recs)
    anchor_file(dest)
    out3 = tmp_path / "report3.json"
    code = main(["verify", "--repo", str(repo), "--sessions", str(dest),
                 "--harness", "events", "--policy", str(policy),
                 "--anchor-file", str(anchor_copy),
                 "--out", str(out3)])
    assert code == 1
    assert json.loads(out3.read_text())["checks"]["anchor"]["status"] \
        == "fail"
