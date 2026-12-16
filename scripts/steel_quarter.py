"""Reconstruct one reviewed historical STEEL quarter, never a strict confirmation."""
import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = Path("reports/block0051")
APPROVAL = Path("data/reviewed_admissions/steel_2002_q4.json")
EVIDENCE = APPROVAL.parent / "evidence" / APPROVAL.name
PAGE = "https://www.thecoaltrader.com/tools/crude-steel-production.html"
URL = "https://www.thecoaltrader.com/tools/crude_steel_db.js"
UNITS = "thousand tonnes (kt)"
STATUS = "research_estimate_not_independently_confirmed"
TARGET = "2002-Q4"
LIMIT = 4_000_000


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("source redirected, review URL")


def fetch(url):
    require(url in (PAGE, URL), "unreviewed endpoint")
    request = urllib.request.Request(url, headers={"User-Agent": "EconomicRFResearch/1.0"})
    with urllib.request.build_opener(NoRedirect).open(request, timeout=25) as r:
        require(r.status == 200 and r.url == url, "unexpected response")
        raw = r.read(LIMIT + 1)
        require(0 < len(raw) <= LIMIT, "empty or oversized source")
        return raw


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def extract(raw, year):
    """Parse only the JSON literal from the published dashboard. Never execute JS."""
    match = re.fullmatch(r"(?:\s*//[^\n]*\n)*\s*const STEEL_DB\s*=\s*(\{.*\});\s*",
                         raw.decode("utf-8"), re.S)
    require(match, "unexpected data wrapper")
    db = json.loads(match[1], object_pairs_hook=unique)
    require(db["iso3"]["Russia"] == "RUS" and "Russia" in db["countries"], "territory")
    require(db["meta"]["units"] == UNITS, "units")
    vintage = db["meta"]["generated_at"]
    require(datetime.fromisoformat(vintage).tzinfo is not None, "missing vintage timezone")
    series = db["monthly"]["Russia"]
    periods = series["periods"]
    require(isinstance(periods, list) and len(set(periods)) == len(periods), "duplicate period")
    for key in ("crude", "source", "revised"):
        require(isinstance(series[key], list) and len(series[key]) == len(periods), "misaligned series")
    months = {}
    for i, p in enumerate(periods):
        if p.startswith(f"{year}-"):
            require(series["source"][i] == "bloomberg", "mixed or changed feed")
            require(series["revised"][i] is True, "unexpected revision flag")
            months[p] = series["crude"][i]
    require(set(months) == {f"{year}-{i:02}" for i in range(1, 13)}, "incomplete year")
    require(all(type(v) is int and v > 0 for v in months.values()), "invalid or undocumented value")
    annual = db["annual"]["Russia"][str(year)]
    require(type(annual) is int and sum(months.values()) == annual, "feed total mismatch")
    return dict(url=URL, sha256=digest(raw), generated_at=vintage, year=year,
                locator="monthly.Russia.crude indexed by monthly.Russia.periods",
                iso3="RUS", units=UNITS, source="bloomberg", revised=True,
                months=months, monthly_series_total=annual)


def download():
    page = fetch(PAGE)
    require(b'src="crude_steel_db.js"' in page and b"historical IISI feed" in page
            and b"Crude Steel Production" in page, "publisher context changed")
    return page, fetch(URL)


def collect(year):
    page, raw = download()
    evidence = extract(raw, year)
    evidence.update(page=PAGE, page_sha256=digest(page),
                    retrieved_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return evidence


def quarter(evidence, period):
    require(re.fullmatch(r"(?:199[1-9]|20[01]\d|202[01])-Q[1-4]", period), "quarter outside grid")
    require(int(period[:4]) == evidence["year"], "wrong vintage year")
    end = 3 * int(period[-1])
    return {f"{period[:4]}-{i:02}": evidence["months"][f"{period[:4]}-{i:02}"]
            for i in range(end - 2, end + 1)}


def scan(rows):
    """Report coverage of open quarterly gaps, never auto-approve a new vintage."""
    steel, = [r for r in rows if r["code"] == "STEEL"]
    gaps = [k for k, value in steel.items() if "-Q" in k and value == ""]
    if not gaps:
        return []
    page, raw = download()
    report = []
    for year in sorted({int(p[:4]) for p in gaps}):
        periods = [p for p in gaps if p.startswith(str(year))]
        try:
            evidence = extract(raw, year)
        except ValueError as exc:
            report.append(dict(periods=periods, blocked=str(exc)))
            continue
        for period in periods:
            total = sum(quarter(evidence, period).values())
            approved = False
            if period == TARGET:
                item = reviewed()
                approved = (digest(raw) == item["sha256"] and total == item["value"]
                            and digest(page) == json.loads(EVIDENCE.read_bytes())["page_sha256"])
            report.append(dict(period=period, candidate_kt=total, reviewed=approved,
                               sha256=evidence["sha256"]))
    return report


def reviewed(online=False):
    approval = APPROVAL.read_bytes()
    require(digest(approval) == "4cfa69681a8c92ed36a1651754fea4dbd4b4c47b228148a4fc68b32a4f24fc8e",
            "review receipt changed")
    item, = json.loads(approval, object_pairs_hook=unique)
    data = EVIDENCE.read_bytes()
    require(item["evidence_file"] == str(EVIDENCE) and digest(data) == item["evidence_sha256"],
            "unreviewed evidence")
    require(item["review_status"] == "approved_research_only" and item["confirmed"] is False
            and item["definition_match_checked"] is True and item["source_independence_checked"] is True
            and item["geography"] == "РФ" and item["unit"] == "тис. т"
            and item["code"] == "STEEL" and item["period"] == TARGET and item["source_url"] == URL,
            "invalid review scope")
    e = json.loads(data, object_pairs_hook=unique)
    if online:
        fresh = collect(e["year"])
        require(all(fresh[k] == v for k, v in e.items() if k != "retrieved_utc"),
                "source changed, review new snapshot")
    require(e["iso3"] == "RUS" and e["units"] == UNITS and e["url"] == URL
            and e["source"] == "bloomberg" and e["revised"] is True, "source definition")
    # Earlier IISI monthly vintage is an overlap check, never an annual residual.
    old = json.loads((BASE / "steel_2002_2003_vintage_review_20261215.json").read_bytes())
    prefix = [e["months"][f"2002-{i:02}"] for i in range(1, 10)]
    require(prefix == old["source_2002"]["months"] and
            sum(prefix) == old["source_2002"]["published_jan_sep"], "IISI overlap")
    selected = quarter(e, TARGET)
    require(len(e["months"]) == 12 and sum(prefix) + sum(selected.values()) == e["monthly_series_total"],
            "monthly reconciliation")
    require(old["annual_2002"]["value"] == item["annual_comparison"]["value_kt"] and
            old["annual_2002"]["value"] - e["monthly_series_total"] == item["reviewed_annual_difference_kt"],
            "unexpected annual discrepancy")
    require(sum(selected.values()) == item["value"], "reviewed total mismatch")
    return dict(period=TARGET, months=selected, value=sum(selected.values()), url=URL,
                sha256=e["sha256"], snapshot=e["retrieved_utc"][:10], status=STATUS,
                overlap=prefix, confirmed=False)


def run(*args, cwd="."):
    return subprocess.check_output(args, cwd=cwd, text=True, timeout=90)


def read_table(root=Path(".")):
    with (root / BASE / "table1.csv").open(newline="", encoding="utf-8-sig") as stream:
        table = csv.DictReader(stream)
        rows = list(table)
        require(len(table.fieldnames) == len(set(table.fieldnames)) == 193, "invalid header")
    require(all(None not in r and None not in r.values() for r in rows), "table width")
    require(len(rows) == len({r["code"] for r in rows}) == 38, "invalid definitions")
    return rows


def check_target(rows, receipt):
    row, = [r for r in rows if r["code"] == "STEEL"]
    require((row["geography"], row["unit"], row["frequency"], row["status"]) ==
            ("РФ", "тис. т", "M", STATUS), "wrong STEEL definition")
    value = row[receipt["period"]]
    require(value in ("", str(receipt["value"])), "refuse to overwrite existing observation")
    return value == ""


def apply(online):
    """Only publish a verified rebuild. Run from the repository root at a committed revision."""
    require(__debug__ and not sys.flags.optimize, "assertions required")
    require(run("git", "branch", "--show-current").strip() != "main", "never update main")
    rows = read_table()
    receipt = reviewed()
    pending = check_target(rows, receipt)
    before = sum(int(r["filled"]) for r in rows)
    if not pending:
        verification = json.loads(run("node", BASE / "verify_tables.mjs"))
        require(verification["all_passed"], "replay verification")
        return dict(status="already_present", before=before, after=before, admitted_cells=0,
                    confirmed_added=0, checks=verification["checks"])
    head = run("git", "rev-parse", "HEAD").strip()
    require(not run("git", "status", "--porcelain"), "commit reviewed inputs before applying")
    if online:
        reviewed(online=True)
    allowed = {BASE / f for f in ("table1.csv", "lineage.csv", "gaps.csv", "summary.json",
                                   "verification.json")} | {Path("docs/chat-history/ENGIE-STATUS.md")}
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        run("git", "clone", "--quiet", "--shared", "--no-checkout", ".", folder)
        run("git", "checkout", "--quiet", "--detach", head, cwd=tmp)
        run("node", BASE / "build_tables.mjs", cwd=tmp)
        check = run("node", BASE / "verify_tables.mjs", cwd=tmp)
        (tmp / BASE / "verification.json").write_text(check)
        run("python3", "scripts/engie_shared/render_status.py", cwd=tmp)
        result = json.loads(run("python3", "scripts/admission_queue/core_delta_guard.py",
                                APPROVAL, cwd=tmp))
        require(result["admitted_cells"] == 1 and result["before"] == before and
                not check_target(read_table(tmp), receipt), "unexpected delta")
        modified = {Path(f) for f in run("git", "diff", "--name-only", cwd=tmp).splitlines()}
        require(modified <= allowed, f"unrelated changes: {modified - allowed}")
        require(run("git", "rev-parse", "HEAD").strip() == head and
                not run("git", "status", "--porcelain"), "checkout changed during rebuild")
        # Only Git's validated, single commit publishes the files to other workers.
        outputs = {path: (tmp / path).read_bytes() for path in modified}
        for path, data in outputs.items():
            path.write_bytes(data)
    return dict(result, status="research_only", confirmed_added=0, code="STEEL",
                period=TARGET, value=receipt["value"], source_sha256=receipt["sha256"],
                before_commit=head, live_source_checked=online)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["scan", "collect", "export", "apply"])
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--year", type=int, default=2002, help="collect candidate only")
    args = parser.parse_args()
    require(args.action == "collect" or args.year == 2002, "new period needs a separate review")
    if args.action == "scan":
        require(not args.offline, "scan needs network")
        result = scan(read_table())
    elif args.action == "collect":
        require(not args.offline, "collection needs network")
        result = collect(args.year)
    else:
        result = apply(online=not args.offline) if args.action == "apply" else reviewed()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
