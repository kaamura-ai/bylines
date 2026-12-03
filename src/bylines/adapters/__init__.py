"""Harness adapters: transcript file -> normalized Events."""

from . import antigravity, claude_code, codex, eventfile, gemini, \
    grok, muse

ADAPTERS = {
    "muse": muse.load_file,
    "claude-code": claude_code.load_file,
    "codex": codex.load_file,
    "gemini": gemini.load_file,
    "grok": grok.load_file,
    "antigravity": antigravity.load_file,
    "events": eventfile.load_file,
}

__all__ = ["ADAPTERS", "antigravity", "claude_code", "codex",
           "eventfile", "gemini", "grok", "muse"]
