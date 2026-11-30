"""The four checks: reproduces, in_window, revised, coverage."""

from __future__ import annotations

import fnmatch
from pathlib import Path

from .events import Event
from .policy import Policy
from .replay import ReplayResult


def load_repo_files(repo: Path) -> dict[str, dict]:
    """All files under repo (excluding .git), with text/binary classification."""
    files: dict[str, dict] = {}
    for path in sorted(repo.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(repo).as_posix()
        if rel.startswith(".git/") or rel == ".git":
            continue
        data = path.read_bytes()
        binary = b"\x00" in data[:8192]
        files[rel] = {
            "bytes": len(data),
            "binary": binary,
            "text": None if binary else data.decode("utf-8", errors="replace"),
        }
    return files


def _matches(rel: str, pat: str) -> bool:
    if fnmatch.fnmatch(rel, pat):
        return True
    if pat.startswith("**/") and fnmatch.fnmatch(rel, pat[3:]):
        return True
    if "/" not in pat and fnmatch.fnmatch(Path(rel).name, pat):
        return True
    return False


def _counted(rel: str, policy: Policy) -> bool:
    if any(_matches(rel, pat) for pat in policy.exclude):
        return False
    return any(_matches(rel, pat) for pat in policy.include)


def run_checks(
    repo_files: dict[str, dict],
    replayed: ReplayResult,
    events: list[Event],
    policy: Policy,
) -> tuple[dict, list[dict]]:
    """Returns (checks, per-file detail rows)."""
    checks: dict = {}
    rows: list[dict] = []

    # ---- per-file line classification (counted, text files only) ----
    tot_lines = tot_authored = tot_unwritten = 0
    for rel, info in sorted(repo_files.items()):
        if info["binary"] or info["text"] is None:
            continue
        if not _counted(rel, policy):
            continue
        lines = info["text"].split("\n")
        authored = sum(1 for ln in lines if replayed.classify(ln) == "authored")
        external = sum(1 for ln in lines if replayed.classify(ln) == "external")
        unknown = len(lines) - authored - external
        state = replayed.states.get(rel)
        match = ("exact" if state is not None and state == info["text"]
                 else "diverged" if state is not None else "none")
        rows.append({
            "path": rel, "lines": len(lines), "authored": authored,
            "external": external, "unknown": unknown,
            "authored_pct": round(authored / len(lines), 4) if lines else 0.0,
            "replay_match": match, "ops": replayed.ops.get(rel, 0),
        })
        tot_lines += len(lines)
        tot_authored += authored
        tot_unwritten += external + unknown

    authored_pct = (tot_authored / tot_lines) if tot_lines else 0.0
    unwritten_pct = (tot_unwritten / tot_lines) if tot_lines else 1.0
    checks["reproduces"] = {
        "status": "pass" if (tot_lines > 0
                             and authored_pct >= policy.authored_min
                             and unwritten_pct <= policy.unwritten_max)
                  else "fail",
        "note": None if tot_lines else "no counted files matched the policy",
        "lines": tot_lines, "authored": tot_authored,
        "unwritten": tot_unwritten,
        "authored_pct": round(authored_pct, 4),
        "unwritten_pct": round(unwritten_pct, 4),
        "authored_min": policy.authored_min,
        "unwritten_max": policy.unwritten_max,
    }

    # ---- in_window ----
    if policy.opens is None and policy.closes is None:
        checks["in_window"] = {"status": "skipped"}
    else:
        violations = [
            e for e in events
            if (policy.opens and e.ts < policy.opens)
            or (policy.closes and e.ts > policy.closes)
        ]
        checks["in_window"] = {
            "status": "pass" if not violations else "fail",
            "events": len(events),
            "violations": len(violations),
            "first_violation": (violations[0].ts.isoformat()
                                if violations else None),
        }

    # ---- revised ----
    revised_files = [
        r["path"] for r in rows
        if r["ops"] >= policy.revised_min_ops and r["replay_match"] == "exact"
    ]
    checks["revised"] = {
        "status": "pass" if len(revised_files) >= policy.revised_min_files
                  else "fail",
        "files": revised_files,
        "min_files": policy.revised_min_files,
        "min_ops": policy.revised_min_ops,
    }

    # ---- coverage ----
    # Files the policy excludes are not part of the submission at all:
    # they are neither counted nor flagged unexplained.  (Discovered by
    # dogfooding: a local .venv/ would otherwise drown the result.)
    coverage_rows = []
    unexplained = []
    for rel, info in sorted(repo_files.items()):
        if any(_matches(rel, pat) for pat in policy.exclude):
            continue
        if rel in replayed.states:
            cls = "reproduced"
        elif rel in policy.declared:
            cls = "declared"
        elif info["binary"]:
            cls = "binary"
        else:
            cls = "unexplained"
            unexplained.append(rel)
        coverage_rows.append({"path": rel, "class": cls})
    if unexplained and policy.unexplained == "fail":
        cov_status = "fail"
    elif unexplained:
        cov_status = "warn"
    else:
        cov_status = "pass"
    checks["coverage"] = {
        "status": cov_status,
        "files": coverage_rows,
        "unexplained": unexplained,
    }

    return checks, rows
