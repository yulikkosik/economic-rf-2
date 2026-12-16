#!/usr/bin/env python3
"""Bounded, deterministic nested research-wave planner. No network, dispatch or admission."""
import argparse
import json
from pathlib import Path

MAX_DEPTH = 3
MAX_LEAVES = 64
MAX_PARALLEL = 16
TARGETS = {
    "STEEL": ("1991-Q1", "1991-Q2", "1991-Q3", "1991-Q4", "2002-Q4", "2026-11"),
}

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
    print("nested wave planner selftest: passed")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("plan", "selftest"))
    args = parser.parse_args()
    if args.command == "selftest":
        selftest()
    else:
        print(json.dumps(plan(), ensure_ascii=False, indent=2))
