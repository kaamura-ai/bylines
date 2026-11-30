"""Harness adapters: transcript file -> normalized Events."""

from . import claude_code, codex, eventfile, muse

ADAPTERS = {
    "muse": muse.load_file,
    "claude-code": claude_code.load_file,
    "codex": codex.load_file,
    "events": eventfile.load_file,
}

__all__ = ["ADAPTERS", "claude_code", "codex", "eventfile", "muse"]
