"""Hash-chain anchoring for redacted bylines event files.

Threat: a redacted `.events.jsonl` bundle is published alongside the repo
it attests, and nothing in bylines v0.3 stopped anyone from editing the
bundle afterwards — changing a write payload, deleting an event, or
reordering events — and still passing verification, because the verifier
replays whatever the file says.

Fix: every record in a bundle is chained to the one before it.  The
hash of record *i* is

    sha256( hash(i-1) || "\\n" || canonical_json(record_i) )

starting from a fixed genesis hash.  `bylines redact` writes a sidecar
`<stem>.chain.json` next to each `.events.jsonl` holding the per-record
hashes and the chain head; `bylines verify --harness events` recomputes
the chain from the bundle on disk and fails on any mismatch — so an
edit, a deletion, an insertion, or a reorder anywhere in the bundle is
caught, and the first mismatching record is named.

A chain proves the bundle is unchanged *since redaction*; it does not
prove the redaction itself was honest (a forger can redact a doctored
transcript and chain that).  Bundles without a sidecar — produced by
bylines < 0.4 — still verify, with the chain check at "warn", so old
attestations keep working.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

GENESIS = "0" * 64
ALGO = "sha256"


def canonical(rec: dict) -> str:
    """Deterministic serialization for hashing (key order independent)."""
    return json.dumps(rec, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


def chain_hashes(records: list[dict]) -> list[str]:
    """Per-record chain hashes, in order."""
    hashes: list[str] = []
    prev = GENESIS
    for rec in records:
        h = hashlib.sha256(
            (prev + "\n" + canonical(rec)).encode("utf-8")).hexdigest()
        hashes.append(h)
        prev = h
    return hashes


def chain_head(records: list[dict]) -> str:
    hashes = chain_hashes(records)
    return hashes[-1] if hashes else GENESIS


def chain_sidecar(events_path: str | Path) -> Path:
    p = Path(events_path)
    return p.with_name(p.stem + ".chain.json")


def read_records(events_path: str | Path, strict: bool = False
                 ) -> list[dict]:
    """All JSON records of an events file, in file order (header first).

    A line that does not parse is never silently dropped (audit F7):
    in verification mode it becomes a sentinel record, so the chain
    hashes diverge and the check fails instead of crashing or - for
    trailing garbage - passing; in strict (producing) mode it raises,
    so a corrupt bundle is never re-chained into a clean one.
    """
    records: list[dict] = []
    with Path(events_path).open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                if strict:
                    raise ValueError(
                        f"unparseable line in {events_path}: "
                        f"{line[:80]!r}")
                records.append({"__bylines_corrupt__": line})
                continue
            if isinstance(rec, dict):
                records.append(rec)
    return records


def write_chain(records: list[dict], out: Path) -> dict:
    """Write the chain sidecar for a list of records; return the manifest."""
    hashes = chain_hashes(records)
    manifest = {
        "bylines_chain": 1,
        "algo": ALGO,
        "events": len(records),
        "head": hashes[-1] if hashes else GENESIS,
        "hashes": hashes,
    }
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)
                   + "\n", encoding="utf-8")
    return manifest


def anchor_file(events_path: str | Path) -> dict:
    """Chain an existing events file in place; return the manifest."""
    records = read_records(events_path, strict=True)
    return write_chain(records, chain_sidecar(events_path))


def verify_file(events_path: str | Path) -> dict:
    """Recompute the chain of an events file against its sidecar.

    Returns {"status": "pass"|"fail"|"missing", ...}.  "missing" means no
    sidecar exists (a pre-0.4 bundle); "fail" names the first record whose
    hash does not match.
    """
    sidecar = chain_sidecar(events_path)
    if not sidecar.is_file():
        return {"status": "missing", "file": str(events_path)}
    try:
        manifest = json.loads(sidecar.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return {"status": "fail", "file": str(events_path),
                "reason": f"unreadable chain file: {exc}"}
    if manifest.get("bylines_chain") != 1 or manifest.get("algo") != ALGO:
        return {"status": "fail", "file": str(events_path),
                "reason": "unsupported chain file format"}
    records = read_records(events_path)
    expected = manifest.get("hashes") or []
    actual = chain_hashes(records)
    if len(actual) != len(expected):
        return {"status": "fail", "file": str(events_path),
                "reason": (f"record count changed: chain has "
                           f"{len(expected)}, file has {len(actual)}"),
                "mismatch_index": min(len(actual), len(expected))}
    for i, (a, e) in enumerate(zip(actual, expected)):
        if a != e:
            return {"status": "fail", "file": str(events_path),
                    "reason": "record hash mismatch",
                    "mismatch_index": i}
    return {"status": "pass", "file": str(events_path),
            "head": manifest.get("head"), "events": len(records)}


def check_chains(session_files: list[Path]) -> dict:
    """The `chain` check for a verify report (events harness only)."""
    results = [verify_file(sf) for sf in session_files]
    chained = [r for r in results if r["status"] in ("pass", "fail")]
    if any(r["status"] == "fail" for r in results):
        bad = next(r for r in results if r["status"] == "fail")
        return {"status": "fail",
                "note": f"chain broken in {bad['file']}: {bad['reason']}"
                        + (f" at record {bad['mismatch_index']}"
                           if bad.get("mismatch_index") is not None else ""),
                "files": [r["file"] for r in results]}
    if not chained:
        return {"status": "warn",
                "note": "no chain files found (bundle predates bylines 0.4; "
                        "run `bylines chain` to anchor it)",
                "files": [r["file"] for r in results]}
    missing = [r for r in results if r["status"] == "missing"]
    if missing:
        # A pass must mean *every* bundle is chained.  Silently
        # dropping unchained bundles from the aggregate would let a
        # tampered, re-chained-or-not bundle hide behind a chained
        # sibling (audit F1).
        names = ", ".join(Path(r["file"]).name for r in missing)
        return {"status": "warn",
                "note": f"{len(chained)} chain(s) verified; "
                        f"{len(missing)} bundle(s) have no chain file: "
                        f"{names}",
                "files": [r["file"] for r in results]}
    return {"status": "pass",
            "note": f"{len(chained)} chain(s) verified",
            "files": [r["file"] for r in results]}


# ---------------------------------------------------------------------------
# External anchoring
#
# The chain proves a bundle is unchanged *since redaction*, but the chain
# sidecar lives next to the bundle: a forger can edit the bundle and
# re-chain it, and the new chain is self-consistent.  An anchor breaks
# that loop.  `bylines anchor` writes a small `<stem>.anchor.json` record
# carrying the chain head; the author publishes that record somewhere
# outside the bundle - committed into the attested repo (git history is
# the witness), pasted into a PR comment, a gist - and a verifier checks
# the bundle against the published anchor.  A re-created bundle has a
# different head, so it fails even though its own chain is intact.
#
# What an anchor proves: the bundle existed with this head at the time
# the anchor was published.  What it does not prove: that the redaction
# itself was honest (same caveat as the chain), or anything about the
# repo before the bundle was made.  bylines never becomes a signing
# authority; anchoring uses external, public witnesses.
# ---------------------------------------------------------------------------

def anchor_sidecar(events_path: str | Path) -> Path:
    p = Path(events_path)
    return p.with_name(p.stem + ".anchor.json")


def write_anchor(events_path: str | Path, out: str | Path | None = None) -> dict:
    """Pin the chain head of a bundle into an anchor record; return it."""
    records = read_records(events_path, strict=True)
    manifest = {
        "bylines_anchor": 1,
        "algo": ALGO,
        "head": chain_head(records),
        "events": len(records),
        "bundle": Path(events_path).name,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    dest = Path(out) if out else anchor_sidecar(events_path)
    dest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)
                    + "\n", encoding="utf-8")
    return manifest


def verify_anchor(events_path: str | Path,
                  anchor_path: str | Path | None = None) -> dict:
    """Check a bundle against its anchor record.

    Returns {"status": "pass"|"fail"|"missing", ...}.  "missing" means no
    anchor record exists (the bundle was never anchored); "fail" means
    the head in the anchor does not match the bundle on disk - the
    bundle was edited or re-created after the anchor was published.
    """
    source = "supplied" if anchor_path else "sidecar"
    ap = Path(anchor_path) if anchor_path else anchor_sidecar(events_path)
    if not ap.is_file():
        return {"status": "missing", "file": str(events_path),
                "anchor": str(ap), "source": source}
    try:
        manifest = json.loads(ap.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return {"status": "fail", "file": str(events_path),
                "anchor": str(ap), "source": source,
                "reason": f"unreadable anchor file: {exc}"}
    if not isinstance(manifest, dict) \
            or manifest.get("bylines_anchor") != 1 \
            or manifest.get("algo") != ALGO:
        return {"status": "fail", "file": str(events_path),
                "anchor": str(ap), "source": source,
                "reason": "unsupported anchor file format"}
    records = read_records(events_path)
    head = chain_head(records)
    if manifest.get("head") != head:
        return {"status": "fail", "file": str(events_path),
                "anchor": str(ap), "source": source,
                "reason": ("anchor head mismatch: bundle was edited or "
                           "re-created after anchoring"),
                "expected": manifest.get("head"), "actual": head}
    return {"status": "pass", "file": str(events_path),
            "anchor": str(ap), "source": source, "head": head,
            "events": len(records)}


def check_anchors(session_files: list[Path],
                  anchor_files: list[str] | None = None) -> dict:
    """The `anchor` check for a verify report (events harness only).

    An anchor file supplied explicitly (``--anchor-file``) is the
    verifier's own evidence: if it cannot be read, is not an anchor
    record, or matches no bundle in this verify, the check fails
    rather than silently falling back to the submitter-side sidecar
    (audit F2).  A sidecar anchor proves less than a supplied one -
    it is published by the same side that produced the bundle - and
    the aggregate note says how many of each were verified (F10).
    A pass requires *every* bundle to be anchored (F1).
    """
    supplied: dict[str, Path] = {}
    supplied_errors: list[str] = []
    for raw in anchor_files or []:
        ap = Path(raw)
        try:
            manifest = json.loads(ap.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            supplied_errors.append(f"{ap}: unreadable anchor file")
            continue
        if not isinstance(manifest, dict) \
                or manifest.get("bylines_anchor") != 1:
            supplied_errors.append(f"{ap}: not a bylines anchor record")
            continue
        bundle = manifest.get("bundle")
        if isinstance(bundle, str) and bundle:
            supplied[bundle] = ap
        if ap.name.endswith(".anchor.json"):
            base = ap.name[: -len(".anchor.json")]
            supplied.setdefault(base, ap)
            supplied.setdefault(base + ".jsonl", ap)
        supplied.setdefault(ap.stem, ap)

    results = []
    used: set[Path] = set()
    for sf in session_files:
        ap = supplied.get(sf.name) or supplied.get(sf.stem)
        if ap is not None:
            used.add(ap)
        results.append(verify_anchor(sf, ap))
    for ap in supplied.values():
        if ap not in used:
            supplied_errors.append(f"{ap}: matches no bundle in this "
                                   "verify")
    files = [r["file"] for r in results]
    if supplied_errors:
        return {"status": "fail",
                "note": "supplied anchor file problem: "
                        + "; ".join(supplied_errors),
                "files": files}
    if any(r["status"] == "fail" for r in results):
        bad = next(r for r in results if r["status"] == "fail")
        return {"status": "fail",
                "note": f"anchor broken in {bad['file']}: {bad['reason']}",
                "files": files}
    anchored = [r for r in results if r["status"] == "pass"]
    if not anchored:
        return {"status": "warn",
                "note": ("no anchor files found (run `bylines anchor` and "
                         "publish the anchor file to pin the chain head "
                         "outside the bundle)"),
                "files": files}
    missing = [r for r in results if r["status"] == "missing"]
    if missing:
        names = ", ".join(Path(r["file"]).name for r in missing)
        return {"status": "warn",
                "note": f"{len(anchored)} anchor(s) verified; "
                        f"{len(missing)} bundle(s) have no anchor: "
                        f"{names}",
                "files": files}
    external = sum(1 for r in anchored if r.get("source") == "supplied")
    sidecar = len(anchored) - external
    return {"status": "pass",
            "note": f"{len(anchored)} anchor(s) verified "
                    f"({external} supplied, {sidecar} sidecar)",
            "files": files}
