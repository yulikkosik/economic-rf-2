#!/usr/bin/env python3
"""Verify a genuine canonical-table delta against a pre-existing checkout.

No source is approved by this guard. It checks only the *effect* of reviewed
adapters after build_tables.mjs and verify_tables.mjs have succeeded.
"""
import csv
import io
import json
import pathlib
import subprocess
import sys

BASE = pathlib.Path("reports/block0051")
FIELDS = ("code", "indicator", "geography", "unit", "frequency", "status", "expected")


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 scripts/admission_queue/core_delta_guard.py expected-changes.json")
    expected = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
    assert isinstance(expected, list) and expected, "nonempty reviewed change list required"
    keys = [(x["code"], x["period"]) for x in expected]
    assert len(keys) == len(set(keys)), "duplicate approved change"
    assert all(isinstance(x["value"], (int, float)) and not isinstance(x["value"], bool)
               and isinstance(x["confirmed"], bool) for x in expected), "invalid change"
    before = list(csv.DictReader(io.StringIO(subprocess.check_output(
        ["git", "show", "HEAD:reports/block0051/table1.csv"], text=True))))
    after = list(csv.DictReader((BASE / "table1.csv").open(encoding="utf-8-sig", newline="")))
    assert len(before) == len(after) == 38
    changed = []
    for old, new in zip(before, after):
        assert all(old[k] == new[k] for k in FIELDS), "definition changed"
        assert old["code"] == new["code"], "reordered indicators"
        delta = 0
        for period in list(old)[10:]:
            if old[period] == new[period]:
                continue
            assert old[period] == "" and new[period] != "", "existing observation changed"
            value = float(new[period])
            assert value >= 0 and value < float("inf"), "nonfinite value"
            changed.append((new["code"], period, value))
            delta += 1
        assert int(new["filled"]) == int(old["filled"]) + delta, "filled counter mismatch"
        assert int(new["confirmed"]) >= int(old["confirmed"]), "confirmation regression"
    observed = {(c, p): v for c, p, v in changed}
    assert len(observed) == len(changed), "duplicate observed change"
    assert set(observed) == set(keys), f"unexpected delta: {set(observed) ^ set(keys)}"
    for item in expected:
        assert observed[item["code"], item["period"]] == float(item["value"]), "wrong value"
    by_code = {}
    for item in expected:
        by_code[item["code"]] = by_code.get(item["code"], 0) + int(item["confirmed"])
    for old, new in zip(before, after):
        assert int(new["confirmed"]) - int(old["confirmed"]) == by_code.get(old["code"], 0), "confirmation mismatch"
    summary = json.loads((BASE / "summary.json").read_text())
    verification = json.loads((BASE / "verification.json").read_text())
    assert verification["all_passed"], "independent verification failed"
    assert summary["catalog_cells"] == sum(int(x["filled"]) for x in after)
    assert summary["catalog_cells"] == sum(int(x["filled"]) for x in before) + len(expected)
    assert summary["confirmed_cells"] == sum(int(x["confirmed"]) for x in after)
    assert summary["catalog_expected"] == 6230
    for name in ("table2.csv", "table3.csv", "table4.csv", "model_candidates.csv"):
        assert (BASE / name).read_bytes() == subprocess.check_output(
            ["git", "show", "HEAD:reports/block0051/" + name]), "forecast changed: " + name
    print(json.dumps({"admitted_cells": len(expected),
                      "before": summary["catalog_cells"] - len(expected),
                      "after": summary["catalog_cells"],
                      "confirmed": summary["confirmed_cells"],
                      "checks": verification["checks"]}))


if __name__ == "__main__":
    main()
