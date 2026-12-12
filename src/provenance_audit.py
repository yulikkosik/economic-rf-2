"""Перевірка походження даних без заяв про незалежне підтвердження чисел."""
import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
FILES = (ROOT / "reports/route_months.csv", ROOT / "reports/mirror_months.csv")
REQUIRED = ("series", "period", "value", "unit", "source", "origin", "url",
            "methodology", "sha256", "confidence", "status")


def audit_file(path):
    issues = []
    rows = 0
    statuses = Counter()
    source_hashes = {}
    seen = set()
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        absent = sorted(set(REQUIRED) - set(reader.fieldnames or ()))
        if absent:
            return {"file": Path(path).name, "rows": 0, "statuses": {},
                    "issues": ["Відсутні стовпці: " + ", ".join(absent)],
                    "independently_verified": False}
        for line, row in enumerate(reader, start=2):
            rows += 1
            status = (row["status"] or "").strip()
            statuses[status or "не вказано"] += 1
            label = f"рядок {line}"
            period = (row["period"] or "").strip()
            if len(period) != 7 or period[4] != "-" or not period[:4].isdigit() or not period[5:].isdigit() or not 1 <= int(period[5:]) <= 12:
                issues.append(f"{label}: некоректний місяць")
            key = (row["series"], row.get("reporter", ""), row["unit"], period)
            if key in seen:
                issues.append(f"{label}: повтор місяця для показника")
            seen.add(key)
            try:
                if not math.isfinite(float(row["value"])):
                    raise ValueError
            except (TypeError, ValueError):
                issues.append(f"{label}: некоректне числове значення")
            parsed = urlparse(row["url"] or "")
            if parsed.scheme != "https" or not parsed.netloc:
                issues.append(f"{label}: відсутнє коректне HTTPS-посилання")
            digest = (row["sha256"] or "").lower()
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                issues.append(f"{label}: некоректний SHA-256")
            if not row["unit"] or not row["methodology"] or not row["origin"]:
                issues.append(f"{label}: неповний опис одиниці, методу або походження")
            if row["url"] in source_hashes and source_hashes[row["url"]] != digest:
                issues.append(f"{label}: різні контрольні суми для одного URL")
            source_hashes[row["url"]] = digest
    return {"file": Path(path).name, "rows": rows, "statuses": dict(sorted(statuses.items())),
            "issues": issues, "independently_verified": False}


def main():
    report = {"files": [audit_file(path) for path in FILES],
              "note": "Перевірено лише структуру і метадані. URL не завантажувалися; SHA-256 не звірялися з оригіналами; економічні значення не підтверджені."}
    target = ROOT / "reports/stage4_provenance_audit.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if any(item["issues"] for item in report["files"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
