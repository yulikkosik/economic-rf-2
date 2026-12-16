#!/usr/bin/env python3
"""Audit real table growth and reviewed admission readiness; never claim success from task counts."""
import csv
import json
from pathlib import Path

CORE = Path("reports/block0051/table1.csv")
REGISTRY = Path("data/admission_queue/registry.json")
EXPECTED = 6230

def diagnose():
    with CORE.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if len(rows) != 38 or sum(int(r["expected"]) for r in rows) != EXPECTED:
        raise ValueError("Unexpected canonical table structure")
    filled = sum(int(r["filled"]) for r in rows)
    confirmed = sum(int(r["confirmed"]) for r in rows)
    if any(int(r["filled"]) > int(r["expected"]) for r in rows):
        raise ValueError("Overfilled indicator")
    zero = [r["code"] for r in rows if int(r["filled"]) == 0]
    approved = registry.get("approved", [])
    if not isinstance(approved, list):
        raise ValueError("Invalid admission queue")
    # The source dispatcher is intentionally research-only; a successful source fetch
    # does not imply a reviewed package or an admissible observation.
    blockers = []
    if not approved:
        blockers.append("no_reviewed_packages_in_admission_queue")
    if zero:
        blockers.append("indicators_with_zero_coverage")
    if not approved and zero:
        blockers.append("source_to_admission_pipeline_not_connected")
    return {"status": "blocked" if blockers else "ready_for_admission_review",
            "core_filled": filled, "core_expected": EXPECTED,
            "core_coverage_pct": round(100*filled/EXPECTED, 4),
            "core_confirmed": confirmed,
            "zero_indicators": zero, "zero_indicator_count": len(zero),
            "approved_package_count": len(approved),
            "generic_admission_supported_codes": sorted({"FED_SPEND","FED_REVENUE","OIL_OUTPUT","GAS_OUTPUT","REFINING","CORP_FAILURES","CASH_WITHDRAWALS"}),
            "generic_admission_supported_count": 7,
            "specialized_adapter_required_count": 31,
            "blockers": blockers,
            "next_action": "obtain and independently review source observations; do not repeat catalog-only tasks",
            "core_admissions": 0}

if __name__ == "__main__":
    result = diagnose()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    Path("productivity-diagnostic.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
