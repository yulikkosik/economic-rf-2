"""Моніторинг редакцій без запису в робочу економічну базу."""

import calendar
import csv
import hashlib
import io
import json
import os
import re
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import build_opener, Request
from zoneinfo import ZoneInfo

from openpyxl import load_workbook

from . import comparisons as c, routes
from .collection import NoRedirect, retry

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {**{k: routes.FILES[k] for k in routes.BOUNDS},
           **{k: c.FILES[k] for k in ("india", "us")}}
CENSUS = "https://www.census.gov/foreign-trade/balance/c4621.html"
ENTSOG = ("https://transparency.entsog.eu/api/v1/operationalData?"
          "pointDirection=bg-tso-0001itp-00549entry&from=2025-01-01&to={}"
          "&indicator=Physical%20Flow&periodType=day&timezone=CET&limit=-1")
PORTALS = {"Bruegel": "https://www.bruegel.org/dataset/european-natural-gas-imports",
           "DGCI&S": "https://tradestat.commerce.gov.in/meidb/default.asp"}


def slot(now):
    local = now.astimezone(ZoneInfo("Europe/Kyiv")) - timedelta(hours=6)
    return f"{local.date()}-{18 if local.hour >= 12 else 6:02}"


@retry
def read(url):
    request = Request(url)
    if url.startswith("https://api.github.com/repos/") and os.environ.get("GH_TOKEN"):
        request.add_unredirected_header("Authorization", "Bearer " + os.environ["GH_TOKEN"])
    with build_opener(NoRedirect).open(request, timeout=25) as response:
        data = response.read(20_000_001)
        if not data or len(data) > 20_000_000:
            raise ValueError("Неприпустимий розмір")
        return data


def series_key(row):
    return "/".join([row.get("reporter", ""), row["series"], row["period"]])


def baseline():
    result = {}
    for name in ("mirror", "route"):
        with (ROOT / f"reports/{name}_months.csv").open(encoding="utf8") as f:
            for row in csv.DictReader(f):
                result[series_key(row)] = row["value"]
    return result


def changes(old, new):
    return [{"key": k, "before": old.get(k), "after": new.get(k),
             "kind": "новий" if k not in old else "відсутній" if k not in new else "перегляд"}
            for k in sorted(old.keys() | new.keys())
            if k not in old or k not in new or Decimal(old[k]) != Decimal(new[k])]


def coverage(values, today):
    result = {}
    for key in values:
        series, period = key.rsplit("/", 1)
        result[series] = max(result.get(series, ""), period)
    return {s: {"last": p, "missing": max(0, (today.year-int(p[:4]))*12 +
                                         today.month-int(p[5:])-1)} for s, p in result.items()}


class Table(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], [], None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag in ("td", "th"):
            self.cell = ""

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(self.cell.strip())
            self.cell = None
        if tag == "tr":
            self.rows.append(self.row)


def census(raw):
    page = raw.decode("utf8", errors="replace")
    if "Russia" not in page or "millions of U.S. dollars" not in page:
        raise ValueError("Невідома країна або одиниця Census")
    table = Table()
    table.feed(page)
    result = {}
    headers = False
    for row in table.rows:
        if len(row) != 4:
            continue
        if row[0].lower() == "month":
            headers = [x.lower() for x in row[1:]] == ["exports", "imports", "balance"]
        if not re.fullmatch(r"[A-Za-z]+ 20[2-9][0-9]", row[0]) or row[0][-4:] < "2025":
            continue
        if not headers:
            raise ValueError("Невідомий порядок колонок США")
        month = datetime.strptime(row[0], "%B %Y").strftime("%Y-%m")
        exp, imp, balance = [Decimal(x.replace(",", "")) for x in row[1:]]
        if abs(exp-imp-balance) > Decimal("0.11"):
            raise ValueError("Не сходиться сальдо")
        for flow, value in (("TO_RU", exp), ("FROM_RU", imp)):
            key = f"US/{flow}/{month}"
            if key in result:
                raise ValueError("Повтор США")
            result[key] = str(c.positive(value)*1000000)
    return result


def pipeline(raw, cutoff=None):
    days = defaultdict(dict)
    for row in json.loads(raw)["operationalData"]:
        if (row["pointKey"].upper() != "ITP-00549" or row["directionKey"] != "entry"
                or row["operatorKey"].upper() != "BG-TSO-0001" or row["indicator"] != "Physical Flow"
                or row["periodType"] != "day" or row["unit"].lower() != "kwh/d"):
            raise ValueError("Перевірити точку, напрям або одиниці ENTSOG")
        day = date.fromisoformat(row["periodFrom"][:10])
        if cutoff and day.isoformat()[:7] > cutoff:
            continue
        group = days[day.isoformat()[:7]]
        if day.day in group:
            raise ValueError("Повтор доби ENTSOG")
        group[day.day] = routes.amount(str(row["value"]))
    return {f"BG/ITP00549_KWH/{m}": str(sum(v.values())) for m, v in days.items()
            if len(v) == calendar.monthrange(int(m[:4]), int(m[5:]))[1]}


def latest(key):
    owner, repo, _, path = SOURCES[key]["url"].split("/", 6)[3:]
    info = json.loads(read(f"https://api.github.com/repos/{owner}/{repo}/commits?path={path}&per_page=1"))[0]
    sha = info["sha"]
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("Хибна версія")
    return (f"https://raw.githubusercontent.com/{owner}/{repo}/{sha}/{path}",
            info["commit"]["committer"]["date"][:10])


def extract(key, raw, cutoff):
    if key == "census":
        return census(raw)
    if key == "entsog":
        return pipeline(raw, cutoff)
    if key in routes.BOUNDS:
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        if key == "lng":
            last = max(r["month"][:7] for r in rows if r["origin"] == "Russia")
        else:
            day = max(datetime.strptime(r["dates"], "%d/%m/%Y").date() for r in rows)
            if day.day < calendar.monthrange(day.year, day.month)[1]:
                day = day.replace(day=1)-timedelta(days=1)
            last = day.isoformat()[:7]
        series = routes.aggregate(key, raw, "2025-01", min(last, cutoff))
        return {f"/{key}/{m}": str(v) for m, v in series.items()}
    if key == "india":
        values = {}
        for m, s, v, *_ in c.india(raw):
            name = f"IN/{s}/{m}"
            if name in values:
                raise ValueError("Повтор Індія")
            values[name] = str(v)
        return values
    with closing(load_workbook(io.BytesIO(raw), read_only=True, data_only=True)) as book:
        values = {}
        for m, s, v, *_ in c.usa(book["Sheet1"], dynamic=True):
            name = f"US/{s}/{m}"
            if name in values:
                raise ValueError("Повтор США")
            values[name] = str(v)
        return values


def validate(key, values, cutoff):
    if not values:
        raise ValueError("Немає повних місяців")
    series = defaultdict(set)
    for name, value in values.items():
        prefix, month = name.rsplit("/", 1)
        if not "2025-01" <= month <= cutoff or date.fromisoformat(month+"-01").isoformat()[:7] != month:
            raise ValueError("Недопустимий місяць")
        routes.amount(value)
        series[prefix].add(month)
    required = {"india": {"IN/FROM_RU", "IN/TO_RU"},
                "us": {"US/FROM_RU", "US/TO_RU"},
                "census": {"US/FROM_RU", "US/TO_RU"},
                "lng": {"/lng"}, "pipe": {"/pipe"}, "entsog": {"BG/ITP00549_KWH"}}
    if set(series) != required.get(key):
        raise ValueError("Невідповідна країна, маршрут або напрямки")
    last = max(max(group) for group in series.values())
    n = (int(last[:4])-2025)*12+int(last[5:])
    expected = {f"{2025+i//12}-{i%12+1:02}" for i in range(n)}
    if any(group != expected for group in series.values()):
        raise ValueError("Пропуски місяців")


def check_history(item):
    """Не замінювати останній повний зріз, якщо публікація втратила місяці."""
    missing = {entry["key"] for group in ("comparison", "revisions")
               for entry in item.get(group, []) if entry["kind"] == "відсутній"}
    if missing:
        raise ValueError(f"Зникли записи ({len(missing)}), перший — {min(missing)}")


def monitor(folder, today, report_file=None):
    folder.mkdir(exist_ok=True, parents=True)
    base = baseline()
    report = {"date": str(today), "coverage": coverage(base, today), "sources": {}}
    direct = {"census": CENSUS, "entsog": ENTSOG.format(today), **PORTALS}
    methods = {"india": "DGCI&S, походження імпорту і призначення експорту, value_usd",
               "us": "Копія Census, 4621, I/E × 10⁶, звірка з IYR/EYR",
               "census": "Census, торгівля товарами, округлені млн дол. × 10⁶, звірка сальдо",
               "entsog": "Фізичний вхід ITP-00549, сума повних діб, походження газу не визначене",
               **routes.METHODS}
    for k in [*SOURCES, *direct]:
        item = report["sources"][k] = {}
        try:
            url, pub = latest(k) if k in SOURCES else (direct[k], None)
            item.update(url=url, published_at=pub, retrieved_at=str(today))
            raw = read(url)
            digest = hashlib.sha256(raw).hexdigest()
            item.update(sha256=digest, size=len(raw))
            if k in PORTALS:
                item["status"] = "доступна сторінка, дані не звірено"
                continue
            if pub and date.fromisoformat(pub) > today:
                raise ValueError("Майбутня публікація")
            cutoff = ((date.fromisoformat(pub) if pub else today).replace(day=1)-timedelta(days=1)).isoformat()[:7]
            values = extract(k, raw, cutoff)
            validate(k, values, cutoff)
            if k == "entsog":
                updates = defaultdict(list)
                for row in json.loads(raw)["operationalData"]:
                    month = row["periodFrom"][:7]
                    stamp = row.get("lastUpdateDateTime")
                    if stamp and f"BG/ITP00549_KWH/{month}" in values:
                        updates[month].append(stamp)
                item["last_update_by_month"] = {m:max(stamps) for m, stamps in updates.items()}
                print(f"::notice::ENTSOG місяців із позначкою оновлення {len(updates)}")
            item["publication_basis"] = "дата копії GitHub" if pub else "дату першої публікації не встановлено"
            old = {name: v for name, v in base.items() if name.startswith(
                {"india":"IN/", "us":"US/", "census":"US/", "pipe":"/pipe/", "lng":"/lng/", "entsog":"BG/"}[k])}
            item.update(methodology=methods[k], unit="кВт·год" if k == "entsog" else
                        "млн м³" if k in routes.BOUNDS else c.USD, confidence="низький",
                        status="потребує перевірки", values=values, coverage=coverage(values, today),
                        comparison=changes(old, values), source=SOURCES.get(k, {}).get("origin", k))
            if k in SOURCES:
                item["new_version"] = digest != SOURCES[k]["sha256"]
            history = folder / k
            history.mkdir(exist_ok=True)
            previous = history / "last.json"
            if previous.exists():
                item["revisions"] = changes(json.loads(previous.read_text())["values"], values)
            check_history(item)
            (history / digest).write_bytes(raw)
            snapshot = json.dumps({f:v for f,v in item.items() if f not in ("comparison","revisions")}, ensure_ascii=False)
            version = history / (digest+".json")
            if not version.exists():
                version.write_text(snapshot)
            previous.write_text(snapshot)
            if k == "entsog":
                print(f"::notice::ENTSOG {digest} {min(values)} … {max(values)} кВт·год")
            if "revisions" in item:
                print(f"::notice::{k} змін від попереднього запуску {len(item['revisions'])}")
        except Exception as error:
            item["error"] = f"{type(error).__name__} {error}"
        label = item.get("error") or f'{len(item.get("values", {}))} рядків, {len(item.get("comparison", []))} відмінностей'
        print(f"::{'warning' if 'error' in item else 'notice'}::{k} {label.splitlines()[0][:180]}")
    (report_file or folder/"report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    lines = ["## Контроль актуальності", "Пропущені завершені місяці після кінця ряду", ""]
    for key, info in report["coverage"].items():
        lines.append(f'- {key} — {info["last"]}, бракує {info["missing"]}')
    for key, item in report["sources"].items():
        if "error" in item:
            lines.append(f"- {key} — помилка отримання або структури, див. звіт поточного запуску")
        elif "values" in item:
            lines.append(f'- {key} — {len(item["values"])} записів, відмінностей від бази {len(item["comparison"])}, '
                         f'змін від попередньої перевірки {len(item.get("revisions", []))}')
        else:
            lines.append(f"- {key} — лише доступність сторінки")
    for key, item in report["sources"].items():
        if key == "entsog" and "values" in item:
            lines += ["", "### ENTSOG — вхід ITP-00549, походження не встановлено",
                      "| Місяць | кВт·год | Останнє оновлення джерела |", "|---|---:|---|"]
            for name, value in sorted(item["values"].items()):
                month = name[-7:]
                stamp = item["last_update_by_month"].get(month, "невідомо")
                lines.append(f"| {month} | {value} | {stamp} |")
            lines.append("")
        if "error" in item:
            continue
        for diff in item.get("revisions", item.get("comparison", [])):
            lines.append(f'- {key} {diff["key"]} — {diff["kind"]}, {diff["before"]} → {diff["after"]} {item["unit"]}')
    lines.append("Результати ізольовані. Достовірність потребує окремого підтвердження.")
    with open(os.environ.get("GITHUB_STEP_SUMMARY", folder/"summary.md"), "a") as out:
        print("\n".join(lines), file=out)
    for key, info in report["coverage"].items():
        if info["missing"]:
            print(f'::warning::{key} бракує завершених місяців — {info["missing"]}')
    return report


if __name__ == "__main__":
    target = os.environ.get("AUDIT_REPORT")
    result = monitor(ROOT / "history", datetime.now(timezone.utc).date(),
                     Path(target) if target else None)
    raise SystemExit(int(any("error" in result["sources"][k] for k in SOURCES)))
