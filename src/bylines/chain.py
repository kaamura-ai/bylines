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


def read_records(events_path: str | Path) -> list[dict]:
    """All JSON records of an events file, in file order (header first)."""
    records: list[dict] = []
    with Path(events_path).open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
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
    records = read_records(events_path)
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
    if not chained:
        return {"status": "warn",
                "note": "no chain files found (bundle predates bylines 0.4; "
                        "run `bylines chain` to anchor it)",
                "files": [r["file"] for r in results]}
    if any(r["status"] == "fail" for r in chained):
        bad = next(r for r in chained if r["status"] == "fail")
        return {"status": "fail",
                "note": f"chain broken in {bad['file']}: {bad['reason']}"
                        + (f" at record {bad['mismatch_index']}"
                           if bad.get("mismatch_index") is not None else ""),
                "files": [r["file"] for r in results]}
    return {"status": "pass",
            "note": f"{len(chained)} chain(s) verified",
            "files": [r["file"] for r in results]}
