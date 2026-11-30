"""Replay semantics: first appearance decides the class of a line."""

from datetime import datetime, timezone

from bylines.events import Event
from bylines.replay import replay, to_relpath

T = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)


def ev(**kw):
    base = dict(ts=T, session_id="s", kind="meta")
    base.update(kw)
    return Event(**base)


def test_external_first_appearance_sticks():
    events = [
        ev(kind="visible", text="line A\nline B"),
        ev(kind="write", path="~/work/demo/app.py",
           content="line A\nline C"),
    ]
    r = replay(events, "demo")
    assert r.classify("line A") == "external"   # seen in output first
    assert r.classify("line B") == "external"
    assert r.classify("line C") == "authored"   # first seen in the write
    assert r.classify("never seen") == "unknown"


def test_write_then_edit_state_and_ops():
    events = [
        ev(kind="write", path="~/work/demo/app.py", content="a\nb\n"),
        ev(kind="edit", path="~/work/demo/app.py", old="b", new="B\nc"),
    ]
    r = replay(events, "demo")
    assert r.states["app.py"] == "a\nB\nc\n"
    assert r.ops["app.py"] == 2


def test_failed_write_is_not_applied():
    events = [ev(kind="write", path="~/work/demo/app.py",
                 content="x", ok=False)]
    r = replay(events, "demo")
    assert "app.py" not in r.states


def test_append_mode():
    events = [
        ev(kind="write", path="~/work/demo/app.py", content="one\n"),
        ev(kind="write", path="~/work/demo/app.py", content="two\n",
           mode="append"),
    ]
    r = replay(events, "demo")
    assert r.states["app.py"] == "one\ntwo\n"


def test_edit_missing_old_text_warns():
    events = [
        ev(kind="write", path="~/work/demo/app.py", content="a\n"),
        ev(kind="edit", path="~/work/demo/app.py", old="zzz", new="q"),
    ]
    r = replay(events, "demo")
    assert r.states["app.py"] == "a\n"
    assert r.warnings


def test_to_relpath():
    assert to_relpath("~/work/demo/src/a.py", "demo") == "src/a.py"
    assert to_relpath("demo/a.py", "demo") == "a.py"
    assert to_relpath("/tmp/elsewhere.py", "demo") is None
    assert to_relpath("relative/a.py", "demo") == "relative/a.py"
    # A nested directory sharing the repo's name is part of the repo:
    # the repo root is the FIRST directory with that name.
    assert (to_relpath("~/workspace/bylines/src/bylines/cli.py", "bylines")
            == "src/bylines/cli.py")
