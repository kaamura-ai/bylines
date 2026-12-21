"""`bylines demo`: a 60-second, zero-setup taste of verification.

Builds a tiny synthetic repo plus the session transcript that supposedly
produced it, verifies the honest version (PASS), then slips in a file the
session never wrote and verifies again (caught). Everything happens in a
temp directory; nothing touches the network or your files.
"""

from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .checks import load_repo_files, run_checks
from .events import Event
from .policy import Policy
from .replay import replay
from .report import badge_line

APP_V1 = '''"""Tiny greeting service."""


def greet(name):
    return "Hello, " + name
'''

APP_V2 = '''"""Tiny greeting service."""


def greet(name, excited=False):
    message = f"Hello, {name}"
    return message + "!" if excited else message
'''

README = """# greeting-service

A tiny greeting service, written by an AI agent in one session.
Run `greet("world", excited=True)` and feel the enthusiasm.
"""

SMUGGLED = '''"""Nobody remembers writing this file."""

import os

TOKEN = os.environ.get("SECRET_TOKEN")
'''


def _events() -> list[Event]:
    base = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    sid = "demo-session"
    return [
        Event(ts=base, session_id=sid, kind="meta"),
        Event(ts=base + timedelta(minutes=1), session_id=sid, kind="write",
              path="app.py", content=APP_V1),
        Event(ts=base + timedelta(minutes=4), session_id=sid, kind="edit",
              path="app.py",
              old='def greet(name):\n    return "Hello, " + name\n',
              new='def greet(name, excited=False):\n'
                  '    message = f"Hello, {name}"\n'
                  '    return message + "!" if excited else message\n'),
        Event(ts=base + timedelta(minutes=6), session_id=sid, kind="write",
              path="README.md", content=README),
        Event(ts=base + timedelta(minutes=7), session_id=sid, kind="meta"),
    ]


def _verify(repo: Path, events: list[Event]) -> dict:
    result = replay(events, repo.name)
    checks, rows = run_checks(load_repo_files(repo), result, events, Policy())
    verdict = ("fail" if any(c.get("status") == "fail"
                             for c in checks.values()) else "pass")
    return {"verdict": verdict, "checks": checks, "files": rows}


def cmd_demo(args) -> int:  # noqa: ARG001 - argparse namespace, unused
    print("bylines demo — a receipt for agent work, in 60 seconds")
    print()
    print("An agent claims it wrote greeting-service in one session.")
    print("bylines replays the session transcript and checks the repo")
    print("against it, line by line.")
    print()
    events = _events()
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "greeting-service"
        repo.mkdir()
        (repo / "app.py").write_text(APP_V2, encoding="utf-8")
        (repo / "README.md").write_text(README, encoding="utf-8")

        print("1) The honest repo:")
        report = _verify(repo, events)
        print(f"   {badge_line(report)}")
        for name, chk in report["checks"].items():
            print(f"     {name}: {chk.get('status')}")
        print()

        print("2) Now someone slips in a file the session never wrote:")
        (repo / "secret.py").write_text(SMUGGLED, encoding="utf-8")
        report = _verify(repo, events)
        print(f"   {badge_line(report)}")
        for path in report["checks"]["coverage"].get("unexplained", []):
            row = next(r for r in report["files"] if r["path"] == path)
            print(f"     {path}: unexplained"
                  f" ({row['authored']}/{row['lines']} lines authored,"
                  f" replay: {row['replay_match']})")
        print()
    print("That is the whole idea: proof, not trust. Point bylines at a")
    print("real repo and a real transcript:")
    print()
    print("  bylines verify --repo . --sessions ~/.claude/projects/<proj> \\")
    print("      --harness claude-code")
    print()
    print("Docs: https://github.com/kaamura-ai/bylines")
    return 0
