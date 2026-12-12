"""Контрольне завантаження зафіксованих відкритих публікацій."""

import csv
import hashlib
import io
import json
import re
import sqlite3
import urllib.request
import time
from functools import wraps
from urllib.error import HTTPError, URLError
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook

from .catalog import load_catalog, save_observation
from .database import annual, connect, register_source
from .validate import finite_number, valid_period

DATA = Path(__file__).resolve().parents[1] / "data"
PILOT = json.loads((DATA / "pilot.json").read_text(encoding="utf8"))
PERIODS = {"steel": ("2017", "2018"), "gas": ("2023", "2024"), "rev": ("2015", "2016")}


def providers():
    catalog = load_catalog()
    result = {}
    covered = set()
    with (DATA / "providers.csv").open(encoding="utf8") as stream:
        for row in csv.DictReader(stream, delimiter="|"):
            codes = set(row["codes"].split())
            if (not codes or not codes <= catalog.keys() or not row["scope"].strip()
                    or not row["url"].startswith("https://") or row["source"] in result):
                raise ValueError("Помилка реєстру джерел")
            result[row["source"]] = row
            covered.update(codes)
    for meta in PILOT.values():
        if meta["source"] not in result:
            raise ValueError("Невідоме джерело контрольного набору")
    if covered != catalog.keys():
        raise ValueError(f"Пропущені показники {catalog.keys() - covered}")
    return result


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("Переадресація за межі затвердженої адреси")


def download(key, folder):
    meta = PILOT[key]
    url = providers()[meta["source"]]["url"]
    if url != meta["url"]:
        raise ValueError("Адреса джерела змінилася")
    return fetch(meta, folder)


def retry(operation):
    """До трьох спроб лише за тимчасових помилок."""
    @wraps(operation)
    def run(*args, **kwargs):
        for attempt in range(3):
            try:
                return operation(*args, **kwargs)
            except HTTPError as error:
                if attempt == 2 or error.code not in (408, 429, 500, 502, 503, 504):
                    raise
            except (URLError, TimeoutError, ConnectionError):
                if attempt == 2:
                    raise
            time.sleep(2**attempt)
    return run


@retry
def fetch(meta, folder):
    url = meta["url"]
    if not re.fullmatch(r"https://raw\.githubusercontent\.com/[\w.-]+/[\w.-]+/[a-f0-9]{40}/[^?#]+", url):
        raise ValueError("Потрібна фіксована версія публікації")
    if not re.fullmatch("[a-f0-9]{64}", meta["sha256"]):
        raise ValueError("Некоректний SHA-256")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / meta["sha256"]
    if not path.exists():
        with urllib.request.build_opener(NoRedirect).open(url, timeout=45) as response:
            raw = response.read(20_000_001)
        if len(raw) > 20_000_000 or hashlib.sha256(raw).hexdigest() != path.name:
            raise ValueError("Неочікуваний розмір або SHA-256")
        with path.open("xb") as stream:
            stream.write(raw)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != path.name:
        raise ValueError("Пошкоджений локальний оригінал")
    return raw, datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).date().isoformat()


def extract(key, raw):
    """Читає лише два історичні роки з кожного ряду."""
    if key == "steel":
        rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        (row,) = [r for r in rows if r["Country"] == "Russia"]
        for year in map(int, PERIODS[key]):
            yield "STEEL", year, row[str(year)], "тис. т", "Worldsteel 2019, Russia, тис. т", ""
        return
    with closing(load_workbook(io.BytesIO(raw), read_only=True, data_only=True,
                               keep_links=False)) as book:
        if key == "gas":
            rows = list(book["Gas Production - Bcm"].iter_rows(max_row=34, values_only=True))
            if rows[2][0] != "Billion cubic metres" or rows[33][0] != "Russian Federation":
                raise ValueError("Невідома одиниця або територія видобутку")
            for year in map(int, PERIODS[key]):
                # Останні стовпці повторюють рік для темпу зростання та частки.
                value = rows[33][rows[2][:56].index(year)]
                yield ("GAS_OUTPUT", year, str(Decimal(str(value)) * 1000), "млн м³",
                       "Gas Production - Bcm, рядок 34, млрд м³ × 1000, без спалення та закачування", "")
        elif key == "rev":
            rows = list(book["X"].iter_rows(max_row=41, values_only=True))
            if (rows[28][3], rows[40][3], rows[10][3:5]) != (
                    "RUB bn", "Total spending", ("Goods import", "USD bn")):
                raise ValueError("Зміна структури або одиниць книги")
            for year in map(int, PERIODS[key]):
                col = rows[28].index(year)
                if rows[3][col] != year:
                    raise ValueError("Не збігаються роки в таблиці")
                yield ("FED_SPEND", year, str(Decimal(str(rows[40][col])) * 1000), "млн руб.",
                       "X, рядок 41, млрд руб. × 1000", "Перевірити касове виконання і першоджерело")
                yield ("IMPORT", year, str(Decimal(str(rows[10][col])) * 1000000), "тис. дол. США",
                       "X, рядок 11, млрд дол. × 1000000", "Світ без розподілу за партнерами, CIF не підтверджено")


def initialize(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS downloads(
        id INTEGER PRIMARY KEY, started TEXT DEFAULT CURRENT_TIMESTAMP,
        source TEXT, url TEXT, sha256 TEXT, result TEXT);
    CREATE TABLE IF NOT EXISTS collected(
        code TEXT, period TEXT, territory TEXT, value TEXT, unit TEXT,
        source TEXT REFERENCES sources(source), url TEXT, published_at TEXT,
        retrieved_at TEXT, methodology TEXT, confidence TEXT, sha256 TEXT, reason TEXT,
        PRIMARY KEY(code,period,territory,source,sha256));
    CREATE VIEW IF NOT EXISTS review_queue AS
        SELECT * FROM collected WHERE reason <> '';
    CREATE VIEW IF NOT EXISTS conflicts AS
        SELECT DISTINCT a.* FROM collected a JOIN collected b
        USING(code,period,territory,unit)
        WHERE a.source <> b.source AND a.value <> b.value;
    """)


def check_period(period, frequency, published):
    """Контроль дати завершення періоду для історичних рядів."""
    if annual(period):
        end_month = 12
    elif frequency != "Y" and valid_period(period, quarterly=frequency == "Q"):
        end_month = int(period[-1]) * 3 if "Q" in period else int(period[-2:])
    else:
        raise ValueError("Період не відповідає каталогу")
    if (int(period[:4]), end_month) >= (published.year, published.month):
        raise ValueError("Потрібна публікація після завершення періоду")


def ingest(db, key, raw, received, *, catalog):
    meta = PILOT[key]
    source = meta["source"]
    provider = providers()[source]
    url = provider["url"]
    digest = hashlib.sha256(raw).hexdigest()
    if url != meta.get("url", url) or digest != meta["sha256"]:
        raise ValueError("Непідтверджене походження файла")
    published = date.fromisoformat(meta["published_at"])
    if (published.isoformat() != meta["published_at"] or date.fromisoformat(received).isoformat() != received
            or not published <= date.fromisoformat(received) <= datetime.now(timezone.utc).date()):
        raise ValueError("Порушено хронологію дат")
    if db.execute("SELECT 1 FROM collected WHERE sha256=? AND source<>?",
                  (digest, source)).fetchone():
        raise ValueError("Та сама копія вже внесена під іншим джерелом")
    existing = db.execute("SELECT reference FROM sources WHERE source=?", (source,)).fetchone()
    if not existing:
        register_source(db, source, url)
    elif existing[0] != url:
        raise ValueError("Джерело вже має інше посилання")
    expected = {(code, period) for code in provider["codes"].split() for period in PERIODS[key]}
    count = 0
    for code, raw_period, value, unit, method, reason in extract(key, raw):
        period = str(raw_period)
        if (code, period) not in expected:
            raise ValueError("Дублікат, невідомий показник або неповний звітний рік")
        expected.remove((code, period))
        check_period(period, catalog[code]["frequency"], published)
        if unit != catalog[code]["unit"] or not finite_number(value) or Decimal(value) < 0:
            raise ValueError("Неприпустиме значення або одиниця")
        territory = "Світ" if code == "IMPORT" else "РФ"
        if key == "rev" and not reason:
            raise ValueError("Вторинна книга потребує ручної перевірки")
        confidence = "низький" if reason else "середній"
        row = dict(code=code, period=period, territory=territory,
                   value=format(Decimal(value).normalize(), "f"), unit=unit, source=source,
                   url=url, published_at=published.isoformat(), retrieved_at=received,
                   methodology=method, confidence=confidence, sha256=digest, reason=reason)
        cursor = db.execute("""INSERT INTO collected VALUES
            (:code,:period,:territory,:value,:unit,:source,:url,:published_at,
             :retrieved_at,:methodology,:confidence,:sha256,:reason)
            ON CONFLICT(code,period,territory,source,sha256) DO NOTHING""", row)
        if not cursor.rowcount:
            stored = db.execute("""SELECT value,unit,url,published_at FROM collected
                WHERE code=:code AND period=:period AND territory=:territory
                AND source=:source AND sha256=:sha256""", row).fetchone()
            if tuple(stored) != tuple(row[k] for k in ("value", "unit", "url", "published_at")):
                raise ValueError("Дублікат із суперечливими даними")
        if cursor.rowcount:
            if not reason:
                save_observation(db, catalog, dict(row, kind="оцінка"))
            count += 1
    if expected:
        raise ValueError(f"Пропущені періоди {sorted(expected)}")
    return count


def collect(db, folder):
    initialize(db)
    registry = providers()
    catalog = load_catalog()
    failures = 0
    for key, meta in PILOT.items():
        source = meta["source"]
        try:
            raw, received = download(key, folder)
            with db:
                count = ingest(db, key, raw, received, catalog=catalog)
            result = f"Нових записів — {count}"
        except (OSError, ValueError, KeyError, ArithmeticError, BadZipFile, sqlite3.Error) as error:
            failures += 1
            result = f"Помилка — {error}"
        with db:
            db.execute("INSERT INTO downloads(source,url,sha256,result) VALUES(?,?,?,?)",
                       (source, registry[source]["url"], meta["sha256"], result))
        print(source, result)
    return failures


if __name__ == "__main__":
    with closing(connect(DATA / "pilot.sqlite3")) as connection:
        raise SystemExit(bool(collect(connection, DATA / "raw" / "collection")))
