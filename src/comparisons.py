"""Дзеркальна торгівля та ізольовані офіційні ціни для порівняння."""

import csv
import hashlib
import io
import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal
from zipfile import BadZipFile

from openpyxl import load_workbook

from .collection import DATA, check_period, fetch, initialize
from .database import connect, register_source
from .validate import finite_number

FILES = json.loads((DATA / "comparisons.json").read_text(encoding="utf8"))
PRICES = {
    7803: ("AI95", "руб./л", "Бензин автомобильный марки АИ-95, л"),
    1111: ("MILK", "руб./л", "Молоко питьевое цельное пастеризованное 2,5-3,2% жирности, л"),
    1501: ("EGGS", "руб./10 шт.", "Яйца куриные, 10 шт."),
    2501: ("POTATO", "руб./кг", "Картофель, кг"),
}
TRADE = {"imports": "FROM_RU", "exports": "TO_RU"}
USD = "дол. США"
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
WINDOWS = {"india": (2025, 22), "us": (2025, 13),
           "price2025": (2025, 12), "price10-2026": (2026, 10)}


def positive(value):
    """У цих зрізах нулі можуть бути заповнювачами. Потрібна ручна перевірка."""
    if not finite_number(str(value)) or Decimal(str(value)) <= 0:
        raise ValueError("Необхідне додатне скінченне число")
    return Decimal(str(value))


def india(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if reader.fieldnames != ["month", "flow", "country", "value_inr", "value_usd"]:
        raise ValueError("Невідома структура або валюта індійської таблиці")
    for row in reader:
        if row["country"] != "RUSSIA" or row["month"] < "2025-01":
            continue
        if row["flow"] not in TRADE or None in row:
            raise ValueError("Некоректний напрямок торгівлі")
        yield (row["month"], TRADE[row["flow"]], positive(row["value_usd"]), USD,
               "IN", "DGCI&S, RUSSIA, value_usd. Імпорт за походженням, експорт за призначенням.")


def usa(sheet, *, dynamic=False):
    rows = sheet.values
    expected = ["year", "CTY_CODE", "CTYNAME"]
    for prefix in "IE":
        expected.extend(prefix + m for m in MONTHS + ["YR"])
    if list(next(rows, ())) != expected:
        raise ValueError("Невідома структура таблиці США")
    for row in rows:
        if str(row[1]) != "4621":
            continue
        year = str(row[0])
        if row[2] != "Russia" or not (year.isdigit() and 2025 <= int(year) <= (date.today().year if dynamic else 2026)):
            raise ValueError("Невідома країна або рік")
        n = 12 if year == "2025" else 1
        if dynamic:
            n = max(i for i in range(1, 13) if row[2+i] or row[15+i])
        for offset, flow in ((3, "FROM_RU"), (16, "TO_RU")):
            values = [positive(v) for v in row[offset:offset+n]]
            if (any(v not in (None, 0) for v in row[offset+n:offset+12])
                    or abs(sum(values) - positive(row[offset+12])) > Decimal("0.0000005")):
                raise ValueError("Місяці не узгоджуються з підсумком США")
            for month, value in enumerate(values, 1):
                yield (f"{year}-{month:02}", flow, value * 1_000_000, USD, "US",
                       "Sheet1, 4621, I/E за місяць × 10⁶. Звірено з IYR/EYR. Базис не підтверджено.")


def prices(book, year, n):
    for month in range(1, n+1):
        sheet = book[f"{month:02}({year})"]
        units, codes, labels, values = sheet.iter_rows(min_row=3, max_row=6, values_only=True)
        if (values[:2] != (643, "Российская Федерация")
                or "на конец периода, рублей за единицу измерения" not in units):
            raise ValueError("Невідома територія або одиниця ціни")
        for code, (series, unit, label) in PRICES.items():
            if codes.count(code) != 1 or labels[codes.index(code)] != label:
                raise ValueError(f"Зміна визначення товару {code}")
            yield (f"{year}-{month:02}", series, positive(values[codes.index(code)]), unit,
                   "RU", f"Росстат, територія 643, код {code}, ціна на кінець місяця. Лише порівняння.")


def parse(key, raw):
    if key == "india":
        yield from india(raw)
    else:
        with closing(load_workbook(io.BytesIO(raw), read_only=True, data_only=True,
                                   keep_links=False)) as book:
            if key == "us":
                yield from usa(book["Sheet1"])
            else:
                yield from prices(book, *WINDOWS[key])


def setup(db):
    initialize(db)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS comparisons(
        series TEXT NOT NULL, period TEXT NOT NULL, reporter TEXT NOT NULL,
        value TEXT NOT NULL, unit TEXT NOT NULL, source TEXT NOT NULL REFERENCES sources,
        origin TEXT NOT NULL, url TEXT NOT NULL, published_at TEXT NOT NULL,
        retrieved_at TEXT NOT NULL, methodology TEXT NOT NULL, sha256 TEXT NOT NULL,
        confidence TEXT NOT NULL, status TEXT NOT NULL,
        PRIMARY KEY(series,period,reporter,origin),
        UNIQUE(series,period,reporter,sha256));
    CREATE VIEW IF NOT EXISTS mirror_months AS SELECT * FROM comparisons
        WHERE reporter IN ('IN','US');
    CREATE VIEW IF NOT EXISTS official_prices AS SELECT * FROM comparisons
        WHERE reporter='RU';
    """)


def verify(meta, raw, received):
    if hashlib.sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError("Не збігається SHA-256")
    published = date.fromisoformat(meta["published_at"])
    day = date.fromisoformat(received)
    if (published.isoformat() != meta["published_at"] or day.isoformat() != received
            or not published <= day <= datetime.now(timezone.utc).date()):
        raise ValueError("Помилка дати публікації чи отримання")
    return published


def store(db, key, raw, received):
    meta = FILES[key]
    published = verify(meta, raw, received)
    year, n = WINDOWS[key]
    official = key.startswith("price")
    units = {s: u for s, u, _ in PRICES.values()} if official else dict.fromkeys(TRADE.values(), USD)
    expected = {(f"{year + i//12}-{i%12+1:02}", s) for i in range(n) for s in units}
    source = meta["source"]
    existing = db.execute("SELECT reference FROM sources WHERE source=?", (source,)).fetchone()
    if not existing:
        register_source(db, source, meta["url"])
    elif existing[0] != meta["url"]:
        raise ValueError("Змінено посилання джерела")
    added = 0
    for period, series, value, unit, reporter, method in parse(key, raw):
        if reporter != {"india": "IN", "us": "US"}.get(key, "RU") or not method.strip():
            raise ValueError("Не збігається країна звіту або відсутня методика")
        if (period, series) not in expected or unit != units[series]:
            raise ValueError("Неочікуваний період, повтор або невідома одиниця")
        expected.remove((period, series))
        check_period(period, "M", published)
        item = (series, period, reporter, format(value.normalize(), "f"), unit, source,
                meta["origin"], meta["url"], meta["published_at"], received, method,
                meta["sha256"], "середній" if key == "india" else "низький", "потребує перевірки")
        old = db.execute("""SELECT * FROM comparisons WHERE series=? AND period=?
                          AND reporter=? AND origin=?""", (*item[:3], meta["origin"])).fetchone()
        if old:
            if old[:9] + old[10:] != item[:9] + item[10:]:
                raise ValueError("Виявлено іншу версію. Потрібне ручне зіставлення")
            continue
        db.execute("INSERT INTO comparisons VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", item)
        added += 1
    if expected:
        raise ValueError(f"Пропущені записи {sorted(expected)}")
    return added


def import_reference(raw, description):
    """Контрольний ряд у млн поточних доларів США."""
    code = "TM.VAL.MRCH.CD.WT"
    info = json.loads(description)
    if (info["indicator"] != code or "c.i.f." not in info["metadata"]
            or "Source: World Trade Organization." not in info["metadata"]):
        raise ValueError("Не підтверджено визначення імпорту")
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    row, = [r for r in rows if r["Country Code"] == "RUS" and r["Indicator Code"] == code]
    if row["Country Name"] != "Russian Federation" or row["Indicator Name"] != "Merchandise imports (current US$)":
        raise ValueError("Змінилася територія або одиниця імпорту")
    return {year: positive(row[year]) / 1_000_000 for year in ("2015", "2016")}


def reference(folder):
    files = []
    for key in ("wto", "wm"):
        raw, received = fetch(FILES[key], folder)
        verify(FILES[key], raw, received)
        files.append(raw)
    return import_reference(*files)


def collect(db, folder):
    setup(db)
    failures = 0
    for key in WINDOWS:
        meta = FILES[key]
        try:
            raw, received = fetch(meta, folder)
            with db:
                count = store(db, key, raw, received)
            result = f"Нових записів — {count}"
        except (ValueError, OSError, KeyError, BadZipFile, sqlite3.Error, csv.Error) as error:
            failures += 1
            result = f"Помилка — {error}"
        with db:
            db.execute("INSERT INTO downloads(source,url,sha256,result) VALUES(?,?,?,?)",
                       (meta["source"], meta["url"], meta["sha256"], result))
        print(meta["source"], result)
    return failures


if __name__ == "__main__":
    with closing(connect(DATA / "pilot.sqlite3")) as db:
        folder = DATA / "raw" / "collection"
        failures = collect(db, folder)
        print("Імпорт WDI, млн дол. США", reference(folder))
        raise SystemExit(bool(failures))
