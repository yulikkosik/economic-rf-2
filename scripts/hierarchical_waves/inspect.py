#!/usr/bin/env python3
"""Offline per-period evidence inventory. Candidate references are NOT verified observations."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from plan import TARGETS, gaps_from_core

ROOT = Path("reports/block0051")
FILES = (
    "steel_1992_1995.csv", "steel_1996_1997_partial.csv",
    "steel_1997_1998_candidate.csv", "steel_1997_1998_reconciliation.csv",
    "steel_1999_2010.csv", "steel_1999_2010_reconciliation.csv",
    "steel_2011_2013.csv", "steel_independence_gate.csv",
)
MAX_BYTES = 2_000_000

def inventory(period, core="reports/block0051/table1.csv"):
    if period not in TARGETS["STEEL"]:
        raise ValueError("Unreviewed period")
    gaps = gaps_from_core(core)
    if period not in gaps:
        return {"period": period, "status": "already-filled", "candidates": [], "admissions": 0}
    year = period[:4]
    candidates = []
    for name in FILES:
        path = ROOT / name
        if not path.is_file():
            continue
        raw = path.read_bytes()
        if len(raw) > MAX_BYTES:
            raise ValueError("Archive exceeds bounded inspection limit")
        text = raw.decode("utf-8-sig")
        if year not in text:
            continue
        candidates.append({"path": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
                           "match": "year-string-only", "reviewed_numeric_evidence": False})
    return {"period": period, "status": "requires-independent-review",
            "candidates": candidates, "admissions": 0,
            "limitation": "Year-text match does not prove period, unit, geography or provenance"}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("period", choices=TARGETS["STEEL"])
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = inventory(a.period)
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"period": a.period, "status": result["status"],
                      "candidate_files": len(result["candidates"]), "admissions": 0}))
