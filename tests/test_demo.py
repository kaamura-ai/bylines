"""`bylines demo` runs end to end and shows both verdicts."""

from bylines.cli import main


def test_demo_shows_pass_then_catch(capsys):
    assert main(["demo"]) == 0
    out = capsys.readouterr().out
    assert "verified — authored 100.0%" in out
    assert "FAILED" in out
    assert "secret.py: unexplained" in out
