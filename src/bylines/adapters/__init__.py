"""Harness adapters: transcript file -> normalized Events."""

from . import muse

ADAPTERS = {
    "muse": muse.load_file,
}

__all__ = ["ADAPTERS", "muse"]
