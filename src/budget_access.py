"""Перевірка відкритих бюджетних публікацій без внесення до SQLite."""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from .monitor import read

BASE = "https://minfin.gov.ru"
PAGES = {
    "minfin": BASE + "/ru/statistics/fedbud/execute",
    "treasury": "https://roskazna.gov.ru/ispolnenie-byudzhetov/federalnyj-byudzhet/",
    "bofit": "https://www.bofit.fi/en/monitoring/weekly/",
    "kse": "https://kse.ua/russia-chartbook/",
}


def check():
    folder = Path("budget-check")
    folder.mkdir(exist_ok=True)
    results = {}
    for name, url in PAGES.items():
        item = results[name] = dict(url=url, checked=datetime.now(timezone.utc).isoformat())
        try:
            body = read(url)
            item["sha256"] = hashlib.sha256(body).hexdigest()
            print(f"::notice::{name} отримано {len(body)} байтів")
            if name == "bofit":
                links = list(dict.fromkeys(re.findall(r'href="([^"]*weekly[^"]*)"',body.decode())))
                for url in [link for link in links if any(word in link.lower() for word in ("budget","2026","2025","russia"))][:12]:
                    print("::notice::BOFIT",url)
            if name == "minfin":
                path, = re.findall(r'href="(/common/upload/library/\d{4}/\d{2}/main/Prilozhenie_3_dannye_109-111_[^"/]*_mes.xlsx)"', body.decode())
                item["workbook"] = BASE + quote(path, safe="/%")
                data = read(item["workbook"])
                item["workbook_sha256"] = hashlib.sha256(data).hexdigest()
                (folder / "monthly.xlsx").write_bytes(data)
                print("::notice::Поточний файл", item["workbook"], item["workbook_sha256"])
        except (OSError, ValueError) as exc:
            item["error"] = str(exc)
            print(f"::warning::{name} {exc}")
    (folder/"access.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    check()
