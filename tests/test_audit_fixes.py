"""Regression tests for the 2026-12-03 defect-discovery audit.

Each test names the finding it pins (see code-audit-20261203/ledger.md).
"""

import json
from pathlib import Path

from bylines.adapters import gemini, grok
from bylines.adapters.eventfile import load_file as load_events
from bylines.chain import check_anchors, check_chains, write_anchor
from bylines.events import Event, parse_ts
from bylines.redact import event_to_record, write_redacted
from bylines.replay import replay

APP = "import os\n\n\ndef main():\n    print('hello')\n"
APP_PATH = "/home/dev/demo/app.py"
TS = "2026-12-02T10:00:00+00:00"


def _bundle(tmp_path: Path, stem: str):
    dest = tmp_path / f"{stem}.events.jsonl"
    evs = [Event(ts=parse_ts(TS), session_id="s1", kind="write",
                 path=APP_PATH, content=APP)]
    write_redacted(evs, "muse", dest)
    return dest


# --- F1: aggregation must not hide unanchored / unchained siblings ---

def test_f1_mixed_anchor_coverage_is_warn_not_pass(tmp_path):
    a = _bundle(tmp_path, "a")
    b = _bundle(tmp_path, "b")
    write_anchor(a)
    result = check_anchors([a, b])
    assert result["status"] == "warn"
    assert "b.events.jsonl" in result["note"]


def test_f1_mixed_chain_coverage_is_warn_not_pass(tmp_path):
    a = _bundle(tmp_path, "a")
    b = _bundle(tmp_path, "b")
    # b loses its chain sidecar (pre-0.4 shape); a stays chained.
    (tmp_path / "b.events.chain.json").unlink()
    result = check_chains([a, b])
    assert result["status"] == "warn"
    assert "b.events.jsonl" in result["note"]


# --- F2: supplied anchor files are matched and never silently skipped

def test_f2_supplied_anchor_without_bundle_field_matches_by_name(tmp_path):
    dest = _bundle(tmp_path, "s1")
    manifest = write_anchor(dest)
    del manifest["bundle"]
    elsewhere = tmp_path / "published"
    elsewhere.mkdir()
    ap = elsewhere / "s1.events.anchor.json"
    ap.write_text(json.dumps(manifest))
    result = check_anchors([dest], [str(ap)])
    assert result["status"] == "pass"
    assert "1 supplied" in result["note"]


def test_f2_unreadable_supplied_anchor_fails(tmp_path):
    dest = _bundle(tmp_path, "s1")
    bad = tmp_path / "broken.anchor.json"
    bad.write_text("this is not json")
    result = check_anchors([dest], [str(bad)])
    assert result["status"] == "fail"


def test_f2_supplied_anchor_for_another_bundle_fails(tmp_path):
    dest = _bundle(tmp_path, "s1")
    other = _bundle(tmp_path, "s2")
    manifest = write_anchor(other)
    ap = tmp_path / "s2.events.anchor.json"
    ap.write_text(json.dumps(manifest))
    result = check_anchors([dest], [str(ap)])
    assert result["status"] == "fail"


# --- F7: a corrupt line in a bundle fails verification, never crashes

def test_f7_corrupt_bundle_line_does_not_crash_chain_check(tmp_path):
    dest = _bundle(tmp_path, "s1")
    with dest.open("a") as fh:
        fh.write("not json at all\n")
    result = check_chains([dest])
    assert result["status"] == "fail"


# --- Gemini helpers ---

def _gemini_session(tmp_path: Path, lines: list[str]) -> Path:
    f = tmp_path / "session-2026-12-02T10-00-abcd1234.jsonl"
    f.write_text("\n".join(lines) + "\n")
    return f


def _g_header():
    return json.dumps({"sessionId": "sg1", "projectHash": "a" * 64,
                       "startTime": "2026-12-02T09:59:00.000Z",
                       "lastUpdated": "2026-12-02T09:59:00.000Z",
                       "kind": "main"})


def _g_call(call_id, name, args, ts, status="success", result="auto"):
    rec = {"id": call_id, "name": name, "args": args, "status": status,
           "timestamp": ts}
    if result == "auto":
        rec["result"] = [{"functionResponse": {
            "id": call_id, "name": name,
            "response": {"output": "ok"}}}]
    elif result is not None:
        rec["result"] = result
    return rec


def _g_msg(mid, ts, calls=None, parts=None):
    rec = {"id": mid, "timestamp": ts, "type": "gemini", "content": parts or []}
    if calls:
        rec["toolCalls"] = calls
    return json.dumps(rec)


# --- F3: non-terminal Gemini statuses are not applied ---

def test_f3_awaiting_approval_write_is_not_ok(tmp_path):
    call = _g_call("c1", "write_file",
                   {"file_path": APP_PATH, "content": APP},
                   "2026-12-02T10:00:00.000Z", status="awaiting_approval",
                   result=None)
    f = _gemini_session(tmp_path, [
        _g_header(), _g_msg("m1", "2026-12-02T10:00:00.000Z", [call])])
    writes = [e for e in gemini.load_file(f) if e.kind == "write"]
    assert len(writes) == 1
    assert writes[0].ok is False


# --- F4: same-name part calls consume outcomes in order ---

def test_f4_part_call_failures_are_attributed_in_order(tmp_path):
    def fc(mid, ts, content):
        return json.dumps({"id": mid, "timestamp": ts, "type": "gemini",
                           "content": [{"functionCall": {
                               "name": "write_file",
                               "args": {"file_path": APP_PATH,
                                        "content": content}}}]})
    def fr(mid, ts, failed):
        resp = {"error": "boom"} if failed else {"output": "ok"}
        return json.dumps({"id": mid, "timestamp": ts, "type": "user",
                           "content": [{"functionResponse": {
                               "name": "write_file", "response": resp}}]})
    f = _gemini_session(tmp_path, [
        _g_header(),
        fc("m1", "2026-12-02T10:00:00.000Z", APP),
        fr("m2", "2026-12-02T10:00:05.000Z", True),
        fc("m3", "2026-12-02T10:01:00.000Z", APP),
        fr("m4", "2026-12-02T10:01:05.000Z", False),
    ])
    writes = [e for e in gemini.load_file(f) if e.kind == "write"]
    assert [w.ok for w in writes] == [False, True]


# --- F9: $rewindTo with an unknown target drops nothing ---

def test_f9_rewind_to_unknown_id_keeps_messages(tmp_path):
    call = _g_call("c1", "write_file",
                   {"file_path": APP_PATH, "content": APP},
                   "2026-12-02T10:00:00.000Z")
    f = _gemini_session(tmp_path, [
        _g_header(), _g_msg("m1", "2026-12-02T10:00:00.000Z", [call]),
        json.dumps({"$rewindTo": "no-such-id"}),
    ])
    writes = [e for e in gemini.load_file(f) if e.kind == "write"]
    assert len(writes) == 1


# --- Grok helpers ---

def _grok_session(tmp_path: Path, rows: list[dict]) -> Path:
    f = tmp_path / "updates.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return f


def _k_upd(ts_s, update):
    return {"timestamp": ts_s, "timestamp_us": ts_s * 1_000_000,
            "method": "session/update",
            "params": {"sessionId": "sk1", "update": update}}


BASE = 1796032800  # 2026-12-02T10:00:00Z-ish; exact value irrelevant


# --- F5: absurd Grok timestamps / shapes never raise ---

def test_f5_absurd_timestamps_and_shapes_do_not_crash(tmp_path):
    rows = [
        {"timestamp": 10**18, "timestamp_us": 10**20,
         "method": "session/update",
         "params": {"sessionId": "sk1", "update": {
             "sessionUpdate": "turn_completed"}}},
        {"timestamp": BASE, "method": "session/update",
         "params": ["not", "a", "dict"]},
        _k_upd(BASE, {"sessionUpdate": "user_message_chunk",
                      "content": {"type": "text", "text": "hi"}}),
    ]
    events = grok.load_file(_grok_session(tmp_path, rows))
    assert any(e.kind == "meta" for e in events)


# --- F6: an unconfirmed Grok write is not applied ---

def test_f6_write_without_update_is_not_ok(tmp_path):
    rows = [
        _k_upd(BASE, {"sessionUpdate": "tool_call", "toolCallId": "c1",
                      "kind": "edit", "status": "in_progress",
                      "rawInput": {"file_path": APP_PATH,
                                   "content": APP}}),
    ]
    writes = [e for e in grok.load_file(_grok_session(tmp_path, rows))
              if e.kind == "write"]
    assert len(writes) == 1
    assert writes[0].ok is False


# --- F8: replace_all edits replay fully and survive redaction ---

def test_f8_grok_replace_all_replays_all_occurrences(tmp_path):
    rows = [
        _k_upd(BASE, {"sessionUpdate": "tool_call", "toolCallId": "c1",
                      "kind": "edit", "status": "in_progress",
                      "rawInput": {"file_path": APP_PATH,
                                   "content": "a = 1\nb = 1\n"}}),
        _k_upd(BASE + 1, {"sessionUpdate": "tool_call_update",
                          "toolCallId": "c1", "status": "completed",
                          "rawOutput": "Wrote file"}),
        _k_upd(BASE + 2, {"sessionUpdate": "tool_call",
                          "toolCallId": "c2", "kind": "edit",
                          "status": "in_progress",
                          "rawInput": {"file_path": APP_PATH,
                                       "old_string": "1",
                                       "new_string": "2",
                                       "replace_all": True}}),
        _k_upd(BASE + 3, {"sessionUpdate": "tool_call_update",
                          "toolCallId": "c2", "status": "completed",
                          "rawOutput": "Edited file"}),
    ]
    events = grok.load_file(_grok_session(tmp_path, rows))
    result = replay(events, "demo")
    assert result.states["app.py"] == "a = 2\nb = 2\n"
    # The flag survives a redact -> events round trip.
    edit = next(e for e in events if e.kind == "edit")
    rec = event_to_record(edit)
    assert rec.get("replace_all") is True
    dest = tmp_path / "rt.events.jsonl"
    write_redacted([edit], "grok", dest)
    loaded = load_events(dest)
    assert loaded[0].extra.get("replace_all") is True
