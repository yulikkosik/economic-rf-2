#!/usr/bin/env python3
"""Bounded, deterministic nested research-wave planner. No network, dispatch or admission."""
import argparse
import csv
import json
from pathlib import Path

MAX_DEPTH = 3
MAX_LEAVES = 64
MAX_PARALLEL = 16
TARGETS = {
    "STEEL": ("1991-Q1", "1991-Q2", "1991-Q3", "1991-Q4", "2002-Q4", "2026-11"),
}

def gaps_from_core(path, code="STEEL"):
    """Read canonical grid without writing it; refuse unexpected uncovered periods."""
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    matches = [row for row in rows if row.get("code") == code]
    if len(matches) != 1:
        raise ValueError("Missing or duplicated core indicator")
    row = matches[0]
    allowed = set(TARGETS[code])
    missing = [p for p in allowed if p not in row]
    if missing:
        raise ValueError("Missing canonical grid columns")
    # The reviewed set must remain the complete gap set, not just an intersection.
    uncovered = [p for p, value in row.items()
                 if p and (p.endswith("-Q1") or p.endswith("-Q2")
                           or p.endswith("-Q3") or p.endswith("-Q4")
                           or (len(p) == 7 and p[4] == "-"))
                 and value == ""]
    if set(uncovered) != set(uncovered).intersection(allowed):
        raise ValueError("New unreviewed gaps; update the approved target list")
    if int(row["filled"]) + len(uncovered) != int(row["expected"]):
        raise ValueError("Core coverage mismatch")
    return [p for p in TARGETS[code] if row[p] == ""]

def plan(code="STEEL", gaps=None, max_leaves=MAX_LEAVES):
    if code not in TARGETS:
        raise ValueError("Unreviewed indicator")
    allowed = TARGETS[code]
    gaps = list(allowed if gaps is None else gaps)
    if len(gaps) != len(set(gaps)) or any(g not in allowed for g in gaps):
        raise ValueError("Unknown or duplicate period")
    if not 1 <= max_leaves <= MAX_LEAVES:
        raise ValueError("Leaf cap")
    if len(gaps) > max_leaves:
        raise ValueError("Capacity exceeded; fail closed")
    children = []
    for period in gaps:
        children.append({
            "id": f"{code}:{period}",
            "depth": 2,
            "period": period,
            "children": [
                {"id": f"{code}:{period}:cached-evidence", "depth": 3,
                 "action": "inspect-existing-evidence", "network": False},
                {"id": f"{code}:{period}:source-review", "depth": 3,
                 "action": "review-provenance", "network": False},
            ],
            "status": "research-only",
        })
    result = {
        "version": 1, "mode": "plan-only", "dispatch": False,
        "core_admissions": 0, "max_depth": MAX_DEPTH,
        "max_parallel": min(MAX_PARALLEL, len(gaps)),
        "root": {"id": "horizontal-data-first", "depth": 0,
                 "children": [{"id": code, "depth": 1, "children": children}]},
    }
    validate(result)
    return result

def validate(result):
    seen = set()
    def walk(node):
        depth = node["depth"]
        if depth > MAX_DEPTH or node["id"] in seen:
            raise ValueError("Recursive or duplicate node")
        seen.add(node["id"])
        for child in node.get("children", []):
            if child["depth"] != depth + 1:
                raise ValueError("Invalid depth")
            walk(child)
    walk(result["root"])
    if result["dispatch"] or result["core_admissions"]:
        raise ValueError("Planner must not dispatch or admit")
    if result["max_parallel"] > MAX_PARALLEL:
        raise ValueError("Parallel cap")

def selftest():
    p = plan()
    assert len(p["root"]["children"][0]["children"]) == 6
    assert p["max_parallel"] == 6
    assert p["core_admissions"] == 0 and p["dispatch"] is False
    assert plan(gaps=[])["max_parallel"] == 0
    for bad in (["1991-Q1", "1991-Q1"], ["1992-Q1"]):
        try:
            plan(gaps=bad)
        except ValueError:
            pass
        else:
            raise AssertionError("Rejected gap was accepted")
    try:
        plan(max_leaves=0)
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid cap accepted")
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        pth = Path(d) / "table1.csv"
        pth.write_text("code,filled,expected," + ",".join(TARGETS["STEEL"]) + "\\n" +
                       "STEEL,0,6," + ",".join([""] * 6) + "\\n")
        assert gaps_from_core(pth) == list(TARGETS["STEEL"])
        pth.write_text("code,filled,expected," + ",".join(TARGETS["STEEL"]) + "\\n" +
                       "STEEL,1,6,10," + ",".join([""] * 5) + "\\n")
        assert len(gaps_from_core(pth)) == 5
    print("nested wave planner selftest: passed")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("plan", "selftest"))
    parser.add_argument("--core", help="Read the current canonical table without modifying it")
    args = parser.parse_args()
    if args.command == "selftest":
        selftest()
    else:
        print(json.dumps(plan(gaps=gaps_from_core(args.core) if args.core else None), ensure_ascii=False, indent=2))
