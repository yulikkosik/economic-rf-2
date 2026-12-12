"""Звірка SHA-256 закріплених першоджерел; не підтверджує економічні числа."""
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
FILES = (ROOT / "reports/route_months.csv", ROOT / "reports/mirror_months.csv")
MAX_BYTES = 30 * 1024 * 1024


def source_manifest(files=FILES):
    sources = defaultdict(lambda: {"expected_hashes": set(), "rows": 0})
    for path in files:
        with Path(path).open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                url = (row.get("url") or "").strip()
                digest = (row.get("sha256") or "").strip().lower()
                entry = sources[url]
                entry["expected_hashes"].add(digest)
                entry["rows"] += 1
    return sources


def compare_bytes(data, expected):
    return hashlib.sha256(data).hexdigest() == expected.lower()


def check_source(url, hashes, fetcher):
    result = {"url": url, "expected_sha256": sorted(hashes), "verified_bytes": False}
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        result["error"] = "Неприпустиме посилання (потрібен HTTPS)"
        return result
    if len(hashes) != 1:
        result["error"] = "Суперечливі SHA-256 у CSV"
        return result
    expected = next(iter(hashes))
    if len(expected) != 64 or any(ch not in "0123456789abcdef" for ch in expected):
        result["error"] = "Некоректна контрольна сума"
        return result
    try:
        data = fetcher(url)
        result["actual_sha256"] = hashlib.sha256(data).hexdigest()
        result["bytes"] = len(data)
        result["verified_bytes"] = compare_bytes(data, expected)
        if not result["verified_bytes"]:
            result["error"] = "SHA-256 не збігається"
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        result["error"] = f"Не вдалося отримати джерело: {type(exc).__name__}"
    return result


def fetch_source(url):
    # Без переходу на довільні перенаправлення: джерела мають бути закріпленими.
    class NoRedirect(__import__("urllib.request", fromlist=["HTTPRedirectHandler"]).HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    opener = __import__("urllib.request", fromlist=["build_opener"]).build_opener(NoRedirect)
    request = Request(url, headers={"User-Agent": "economic-rf-2-source-audit/1.0"})
    with opener.open(request, timeout=20) as response:
        length = response.headers.get("Content-Length")
        if length and int(length) > MAX_BYTES:
            raise ValueError("Завеликий файл")
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("Завеликий файл")
        return data


def main():
    report = {"sources": [], "note": "Збіг SHA-256 підтверджує лише байти джерела, а не правильність економічної методики чи чисел."}
    for url, entry in sorted(source_manifest().items()):
        result = check_source(url, entry["expected_hashes"], fetch_source)
        result["referenced_rows"] = entry["rows"]
        report["sources"].append(result)
    output = ROOT / "reports/stage4_source_hash_audit.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["sources"] and all(item["verified_bytes"] for item in report["sources"]) else 1


if __name__ == "__main__":
    sys.exit(main())
