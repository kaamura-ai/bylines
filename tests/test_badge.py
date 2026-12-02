"""Badge rendering: SVG from a report.json, plus the CLI subcommand."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from bylines.badge import badge_markdown, badge_texts, render_badge_svg
from bylines.cli import main

PASS_REPORT = {
    "tool": "bylines",
    "verdict": "pass",
    "checks": {"reproduces": {"status": "pass", "authored_pct": 0.774}},
}

FAIL_REPORT = {
    "tool": "bylines",
    "verdict": "fail",
    "checks": {"reproduces": {"status": "fail", "authored_pct": 0.0}},
}


def test_badge_texts_pass():
    label, value, passed = badge_texts(PASS_REPORT)
    assert label == "bylines"
    assert value == "verified · authored 77.4%"
    assert passed is True


def test_badge_texts_fail():
    _, value, passed = badge_texts(FAIL_REPORT)
    assert value == "failed · authored 0.0%"
    assert passed is False


def test_badge_svg_is_valid_self_contained_xml():
    svg = render_badge_svg(PASS_REPORT)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert "verified · authored 77.4%" in svg
    # self-contained: no external references
    assert "http://" not in svg.replace("http://www.w3.org/2000/svg", "")
    assert "href" not in svg


def test_badge_svg_colors_reflect_verdict():
    assert "#4c1" in render_badge_svg(PASS_REPORT)
    assert "#e05d44" in render_badge_svg(FAIL_REPORT)


def test_badge_svg_missing_checks_defaults_to_zero():
    svg = render_badge_svg({"tool": "bylines", "verdict": "pass", "checks": {}})
    assert "authored 0.0%" in svg


def test_badge_markdown_snippet():
    md = badge_markdown(PASS_REPORT, "badge.svg")
    assert md == "![bylines: verified · authored 77.4%](badge.svg)"


def test_cli_badge_writes_svg_and_prints_snippet(tmp_path, capsys):
    report = tmp_path / "report.json"
    report.write_text(json.dumps(PASS_REPORT))
    out = tmp_path / "my-badge.svg"
    code = main(["badge", "--report", str(report), "--out", str(out)])
    assert code == 0
    assert out.exists()
    ET.fromstring(out.read_text())
    printed = capsys.readouterr().out.strip()
    assert printed == "![bylines: verified · authored 77.4%](my-badge.svg)"


def test_cli_badge_rejects_non_report(tmp_path):
    bogus = tmp_path / "bogus.json"
    bogus.write_text(json.dumps({"hello": "world"}))
    code = main(["badge", "--report", str(bogus),
                 "--out", str(tmp_path / "b.svg")])
    assert code == 2
    assert not (tmp_path / "b.svg").exists()
