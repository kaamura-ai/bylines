"""bylines CLI: verify / report."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .adapters import ADAPTERS
from .checks import load_repo_files, run_checks
from .demo import cmd_demo
from .events import Event
from .policy import Policy
from .replay import replay
from .report import badge_line, render_md


def _collect_session_files(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            files.extend(sorted(p.rglob("*.jsonl")))
        elif p.is_file():
            files.append(p)
        else:
            raise SystemExit(f"sessions path not found: {raw}")
    # Antigravity writes a condensed transcript.jsonl next to the
    # complete transcript_full.jsonl; collecting both would double
    # every event.  The full file wins wherever both exist.
    full_dirs = {f.parent for f in files
                 if f.name == "transcript_full.jsonl"}
    if full_dirs:
        files = [f for f in files
                 if not (f.name == "transcript.jsonl"
                         and f.parent in full_dirs)]
    return files


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_head(repo: Path) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or None if out.returncode == 0 else None
    except Exception:
        return None


def _slice_by_anchor(events: list[Event], anchor: str) -> tuple[list[Event], bool]:
    """Drop events before the first event that mentions the anchor.

    Mirrors how submission bundles cut sessions at the moment the repo was
    first referenced, so pre-existing history cannot poison the window or
    the line classification.
    """
    hits = [e.ts for e in events
            if any(anchor in (t or "") for t in
                   (e.path, e.content, e.new, e.text))]
    if not hits:
        return events, False
    start = min(hits)
    return [e for e in events if e.ts >= start], True


def cmd_verify(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        print(f"repo not found: {repo}", file=sys.stderr)
        return 2
    adapter = ADAPTERS.get(args.harness)
    if adapter is None:
        print(f"unknown harness: {args.harness}", file=sys.stderr)
        return 2
    if getattr(args, "anchor_file", None) and args.harness != "events":
        # --anchor-file only has meaning for redacted bundles; saying
        # so beats silently ignoring the verifier's evidence (F11).
        print("--anchor-file applies only to --harness events",
              file=sys.stderr)
        return 2

    session_files = _collect_session_files(args.sessions)
    if not session_files:
        print("no session files found", file=sys.stderr)
        return 2

    events: list[Event] = []
    session_meta = []
    for sf in session_files:
        evs = adapter(sf)
        events.extend(evs)
        session_meta.append({
            "file": str(sf), "sha256": _sha256(sf), "events": len(evs),
        })

    if args.no_anchor:
        anchor = None
    elif args.anchor:
        anchor = args.anchor
    elif args.harness == "events":
        # Bylines event files are already scoped by their producer
        # (see `bylines redact --anchor`); use them as-is.
        anchor = None
    else:
        anchor = repo.name
    anchor_found = None
    if anchor:
        events, anchor_found = _slice_by_anchor(events, anchor)
    events.sort(key=lambda e: e.ts)

    policy = Policy.load(args.policy)
    result = replay(events, repo.name)
    repo_files = load_repo_files(repo)
    checks, rows = run_checks(repo_files, result, events, policy)
    if args.harness == "events":
        from .chain import check_anchors, check_chains
        checks["chain"] = check_chains(session_files)
        checks["anchor"] = check_anchors(session_files,
                                         args.anchor_file)

    verdict = ("fail" if any(c.get("status") == "fail"
                             for c in checks.values()) else "pass")
    report = {
        "schema": 1,
        "tool": "bylines",
        "version": __version__,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "verdict": verdict,
        "repo": {"path": str(repo), "name": repo.name,
                 "commit": _git_head(repo)},
        "inputs": {
            "harness": args.harness,
            "sessions": session_meta,
            "anchor": anchor if anchor_found else None,
            "events_total": len(events),
            "ts_min": result.ts_min.isoformat() if result.ts_min else None,
            "ts_max": result.ts_max.isoformat() if result.ts_max else None,
        },
        "policy": policy.as_dict(),
        "files": rows,
        "checks": checks,
        "warnings": result.warnings[:50],
    }

    if args.out:
        Path(args.out).write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md = render_md(report)
    if args.md:
        Path(args.md).write_text(md, encoding="utf-8")
    print(badge_line(report))
    for name, chk in checks.items():
        print(f"  {name}: {chk.get('status')}")
    return 0 if verdict == "pass" else 1


def cmd_report(args: argparse.Namespace) -> int:
    report = json.loads(Path(args.infile).read_text(encoding="utf-8"))
    md = render_md(report)
    if args.md:
        Path(args.md).write_text(md, encoding="utf-8")
    else:
        print(md)
    return 0


def cmd_redact(args: argparse.Namespace) -> int:
    from .redact import write_redacted

    adapter = ADAPTERS.get(args.harness)
    if adapter is None:
        print(f"unknown harness: {args.harness}", file=sys.stderr)
        return 2
    session_files = _collect_session_files(args.sessions)
    if not session_files:
        print("no session files found", file=sys.stderr)
        return 2
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    loaded = [(sf, adapter(sf)) for sf in session_files]
    if args.anchor:
        union = [e for _, evs in loaded for e in evs]
        sliced, found = _slice_by_anchor(union, args.anchor)
        if found and sliced:
            start = min(e.ts for e in sliced)
            loaded = [(sf, [e for e in evs if e.ts >= start])
                      for sf, evs in loaded]
    if args.path_prefix:
        prefix = args.path_prefix.rstrip("/")
        loaded = [(sf, [e for e in evs
                        if e.kind not in ("write", "edit")
                        or (e.path or "").startswith(prefix)])
                  for sf, evs in loaded]
    total = 0
    for sf, evs in loaded:
        dest = out_dir / (sf.stem + ".events.jsonl")
        manifest = write_redacted(evs, args.harness, dest)
        total += len(evs)
        print(f"{sf.name} -> {dest} ({len(evs)} events, "
              f"chain {manifest['head'][:12]}...)")
    print(f"redacted {total} events from {len(session_files)} file(s); "
          "verify with --harness events")
    return 0


def cmd_badge(args: argparse.Namespace) -> int:
    from .badge import badge_markdown, render_badge_svg

    try:
        report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read report: {exc}", file=sys.stderr)
        return 2
    if report.get("tool") != "bylines" or "verdict" not in report:
        print("not a bylines report.json", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.write_text(render_badge_svg(report), encoding="utf-8")
    print(badge_markdown(report, out.name))
    return 0


def cmd_chain(args: argparse.Namespace) -> int:
    from .chain import anchor_file

    session_files = _collect_session_files(args.sessions)
    if not session_files:
        print("no session files found", file=sys.stderr)
        return 2
    for sf in session_files:
        try:
            manifest = anchor_file(sf)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(f"{sf.name}: chain head {manifest['head'][:16]}... "
              f"({manifest['events']} records)")
    return 0


def cmd_anchor(args: argparse.Namespace) -> int:
    from .chain import write_anchor

    session_files = _collect_session_files(args.sessions)
    if not session_files:
        print("no session files found", file=sys.stderr)
        return 2
    for sf in session_files:
        try:
            manifest = write_anchor(sf)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(f"{sf.name}: anchor head {manifest['head'][:16]}... "
              f"({manifest['events']} records) -> "
              f"{Path(manifest['bundle']).stem}.anchor.json")
        print("  publish the anchor file outside the bundle "
              "(commit it to the repo, paste it in a PR comment, "
              "or a gist) so a re-created bundle is caught")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bylines", description=__doc__)
    parser.add_argument("--version", action="version",
                        version=f"bylines {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    v = sub.add_parser("verify", help="verify a repo against session transcripts")
    v.add_argument("--repo", required=True)
    v.add_argument("--sessions", nargs="+", required=True,
                   help="session .jsonl files or directories containing them")
    v.add_argument("--harness", default="muse")
    v.add_argument("--policy", default=None)
    v.add_argument("--anchor", default=None,
                   help="slice sessions from first mention (default: repo name)")
    v.add_argument("--no-anchor", action="store_true")
    v.add_argument("--anchor-file", nargs="*", default=None,
                   help="anchor record(s) to check bundles against "
                        "(events harness; default: <stem>.anchor.json "
                        "next to each bundle)")
    v.add_argument("--out", default=None, help="write report.json here")
    v.add_argument("--md", default=None, help="write report.md here")
    v.set_defaults(func=cmd_verify)

    r = sub.add_parser("report", help="render a report.json as Markdown")
    r.add_argument("--in", dest="infile", required=True)
    r.add_argument("--md", default=None)
    r.set_defaults(func=cmd_report)

    x = sub.add_parser("redact",
                       help="write redacted bylines event files from raw "
                            "transcripts (prompts and tool outputs removed; "
                            "outputs survive as per-line hashes)")
    x.add_argument("--sessions", nargs="+", required=True,
                   help="session .jsonl files or directories containing them")
    x.add_argument("--harness", default="muse",
                   help="source harness (default: muse)")
    x.add_argument("--anchor", default=None,
                   help="slice events from the first mention of this "
                        "string before redacting (e.g. the repo name); "
                        "recommended for full-history session files")
    x.add_argument("--path-prefix", default=None,
                   help="drop write/edit events whose session-side path "
                        "does not start with this prefix; use it to scope "
                        "a bundle to one project when a session touched "
                        "several (their payloads would otherwise be kept)")
    x.add_argument("--out", required=True,
                   help="output directory for *.events.jsonl files")
    x.set_defaults(func=cmd_redact)

    b = sub.add_parser("badge",
                       help="render a verified badge (SVG) from a "
                            "report.json and print the Markdown snippet "
                            "to paste next to it")
    b.add_argument("--report", required=True, help="report.json from verify")
    b.add_argument("--out", default="badge.svg",
                   help="where to write the SVG (default: badge.svg)")
    b.set_defaults(func=cmd_badge)

    c = sub.add_parser("chain",
                       help="anchor existing *.events.jsonl bundles: write "
                            "a hash-chain sidecar next to each one so later "
                            "tampering is caught by verify")
    c.add_argument("--sessions", nargs="+", required=True,
                   help="events .jsonl files or directories containing them")
    c.set_defaults(func=cmd_chain)

    a = sub.add_parser(
        "anchor",
        help="pin a bundle's chain head outside the bundle: write a "
             "<stem>.anchor.json record to publish (commit it to the "
             "attested repo, a PR comment, or a gist) so a re-created "
             "bundle is caught by verify")
    a.add_argument("--sessions", nargs="+", required=True,
                   help="events .jsonl files or directories containing them")
    a.set_defaults(func=cmd_anchor)

    d = sub.add_parser("demo",
                       help="60-second zero-setup demo: verify a synthetic "
                            "repo against its session, then catch a "
                            "smuggled file")
    d.set_defaults(func=cmd_demo)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
