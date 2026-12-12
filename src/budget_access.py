"""Перевірка відкритих бюджетних публікацій без внесення до SQLite."""
import hashlib
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from .monitor import read

BASE = "https://minfin.gov.ru"
PAGES = {
    "minfin": BASE + "/ru/document?id_4=80042-kratkaya_ezhemesyachnaya_informatsiya_ob_ispolnenii_federalnogo_byudzheta_mlrd_rub._nakopleno_s_nachala_goda",
    "minfin_oct": BASE + "/common/upload/library/2026/10/main/Prilozhenie_3_dannye_109-111_%E2%80%94_mes.xlsx",
    "treasury": "https://roskazna.gov.ru/ispolnenie-byudzhetov/federalnyj-byudzhet/",
    "bofit": "https://www.bofit.fi/en/monitoring/weekly/2026/vw202647_1/",
    "bofit_fi": "https://www.bofit.fi/fi/seuranta/viikkokatsaus/2026/vw202647_1/",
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
            if name in ("bofit", "bofit_fi"):
                text = html.unescape(body.decode())
                clean = " ".join(re.sub("<[^>]+>", " ", text).split())
                for sentence in re.findall(r".{0,75}5[.,]2 .{0,110}",clean)[:2]:
                    print("::notice::",name,sentence)
                item["translations"] = list(dict.fromkeys(re.findall(r'href="([^"]*/fi/[^"]*202647[^"]*)"', text)))
                print("::notice::Мовні версії",item["translations"][:3])
                print("::notice::Дата",re.findall(r"(?:.{0,25}2026-11-..|.{0,15}(?:November|Nov) .{0,12}2026|.{0,10}11/..?/2026)", text)[:5])
                paragraphs = [" ".join(re.sub("<[^>]+>", " ", p).split()) for p in
                              re.findall("<p(?: [^>]*)?>(.*?)</p>", text, re.S)]
                snippets = [p for p in paragraphs if re.search(r"budget|deficit|alijääm|budjet|ruplaa", p, re.I)]
                item["fragments"] = [p[:360] for p in snippets[:2]]
                print("::notice::",name,item["sha256"],re.findall(r"\d{1,2}\.\d{1,2}\.2026",text)[:3])
                for p in snippets[:2]:
                    print("::notice::",name,p[:220])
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
