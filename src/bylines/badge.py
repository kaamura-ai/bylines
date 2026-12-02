"""Verified badge: render a report.json as a self-contained SVG badge.

The badge is a static shields-style image (label + verdict + authored %)
generated locally from a report — no external badge service, no network.
An author pastes the Markdown snippet next to the badge file and the
receipt travels with the repo.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

# shields.io-style palette
_PASS = "#4c1"
_FAIL = "#e05d44"
_LABEL_BG = "#555"
_FONT = "Verdana,Geneva,DejaVu Sans,sans-serif"


def _text_width(text: str) -> float:
    """Approximate rendered width of `text` at font-size 11.

    Good enough for badge geometry (Verdana averages ~6.5px per char at
    this size); the badge pads generously so small errors are invisible.
    """
    narrow = set("ilj.,:;'!| ")
    wide = set("mwMW%@")
    width = 0.0
    for ch in text:
        if ch in narrow:
            width += 3.5
        elif ch in wide:
            width += 9.5
        elif ch.isupper() or ch.isdigit():
            width += 7.0
        else:
            width += 6.2
    return width


def badge_texts(report: dict) -> tuple[str, str, bool]:
    """(label, value, passed) shown on the badge for a report."""
    repro = report.get("checks", {}).get("reproduces", {})
    authored = repro.get("authored_pct", 0.0)
    passed = report.get("verdict") == "pass"
    verdict = "verified" if passed else "failed"
    return "bylines", f"{verdict} · authored {authored * 100:.1f}%", passed


def render_badge_svg(report: dict) -> str:
    label, value, passed = badge_texts(report)
    color = _PASS if passed else _FAIL
    lw = _text_width(label) + 12
    vw = _text_width(value) + 12
    total = lw + vw
    lx = lw / 2
    vx = lw + vw / 2
    title = escape(f"{label}: {value}")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total:.0f}" '
        f'height="20" role="img" aria-label="{title}">'
        f"<title>{title}</title>"
        '<linearGradient id="s" x2="0" y2="100%">'
        '<stop offset="0" stop-color="#bbb" stop-opacity=".1"/>'
        '<stop offset="1" stop-opacity=".1"/></linearGradient>'
        f'<clipPath id="r"><rect width="{total:.0f}" height="20" rx="3" '
        'fill="#fff"/></clipPath>'
        '<g clip-path="url(#r)">'
        f'<rect width="{lw:.0f}" height="20" fill="{_LABEL_BG}"/>'
        f'<rect x="{lw:.0f}" width="{vw:.0f}" height="20" fill="{color}"/>'
        f'<rect width="{total:.0f}" height="20" fill="url(#s)"/></g>'
        f'<g fill="#fff" text-anchor="middle" font-family="{_FONT}" '
        'font-size="11">'
        f'<text x="{lx:.1f}" y="15" fill="#010101" fill-opacity=".3">'
        f"{escape(label)}</text>"
        f'<text x="{lx:.1f}" y="14">{escape(label)}</text>'
        f'<text x="{vx:.1f}" y="15" fill="#010101" fill-opacity=".3">'
        f"{escape(value)}</text>"
        f'<text x="{vx:.1f}" y="14">{escape(value)}</text>'
        "</g></svg>\n"
    )


def badge_markdown(report: dict, svg_name: str = "badge.svg") -> str:
    """Markdown snippet the author pastes to show the badge."""
    label, value, _ = badge_texts(report)
    return f"![{label}: {value}]({svg_name})"
