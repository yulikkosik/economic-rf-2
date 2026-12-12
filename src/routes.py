"""Два окремі фізичні ряди постачання газу до ЄС. Не є вартістю експорту."""

import calendar
import csv
import hashlib
import io
import json
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import sqlite3

from .collection import DATA, PILOT, check_period, fetch, initialize
from .database import connect, register_source

FILES = json.loads((DATA / "audit.json").read_text(encoding="utf8"))
METHODS = {
    "lng": "РФ → ЄС-27, СПГ. Bloomberg через Bruegel, valueMcm за місяць, звірено з тоннами × 0,00138.",
    "pipe": "TurkStream → ЄС. Сума добових млн м³ Bruegel лише за повні календарні місяці.",
}
BOUNDS = {"lng": ("2025-01", "2026-11"), "pipe": ("2025-01", "2025-10")}


def amount(text):
    if not text or "_" in text:
        raise ValueError("Порожнє або хибне значення")
    value = Decimal(text)
    if not value.is_finite() or value < 0:
        raise ValueError("Неприпустимий обсяг")
    return value


def aggregate(key, raw, start, end):
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    required = ({"month", "origin", "originGroup", "valueTonnes", "valueMcm"}
                if key == "lng" else {"dates", "Russia", "Turkstream"})
    if not required <= set(rows.fieldnames or []) or len(rows.fieldnames) != len(set(rows.fieldnames)):
        raise ValueError("Змінилися назви полів або одиниці")
    values = {}
    for row in rows:
        if key == "lng":
            if row["origin"] != "Russia":
                continue
            day = date.fromisoformat(row["month"])
        else:
            day = datetime.strptime(row["dates"], "%d/%m/%Y").date()
        period = day.isoformat()[:7]
        if not start <= period <= end:
            continue
        if day in values:
            raise ValueError(f"Повтор дати {day}")
        if key == "lng":
            if day.day != calendar.monthrange(day.year, day.month)[1] or row["originGroup"] != "Russia":
                raise ValueError("Некоректна дата або походження СПГ")
            value = amount(row["valueMcm"])
            if abs(value - amount(row["valueTonnes"]) * Decimal("0.00138")) > Decimal("0.000001"):
                raise ValueError("Не узгоджуються тонни й млн м³")
        else:
            value = amount(row["Turkstream"])
            if value > amount(row["Russia"]):
                raise ValueError("Потік перевищує загальний обсяг з РФ")
        values[day] = value

    totals = {}
    for year in range(int(start[:4]), int(end[:4]) + 1):
        for month in range(1, 13):
            period = f"{year}-{month:02}"
            if start <= period <= end:
                last = calendar.monthrange(year, month)[1]
                days = [last] if key == "lng" else range(1, last + 1)
                try:
                    totals[period] = sum(values[date(year, month, n)] for n in days)
                except KeyError as error:
                    raise ValueError(f"Пропущена дата {error}") from error
    return totals


def prepare(db):
    initialize(db)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS route_months(
        series TEXT NOT NULL, period TEXT NOT NULL, value TEXT NOT NULL,
        unit TEXT NOT NULL CHECK(unit='млн м³'), source TEXT NOT NULL REFERENCES sources,
        origin TEXT NOT NULL, url TEXT NOT NULL, published_at TEXT NOT NULL,
        retrieved_at TEXT NOT NULL, methodology TEXT NOT NULL, confidence TEXT NOT NULL,
        sha256 TEXT NOT NULL, status TEXT NOT NULL,
        PRIMARY KEY(series,period,source), UNIQUE(series,period,origin,sha256));
    CREATE TABLE IF NOT EXISTS pilot_checks(
        code TEXT, period TEXT, sha256 TEXT, origin TEXT, status TEXT NOT NULL
        CHECK(status IN ('підтверджено','суперечливо','потребує перевірки','відхилено')),
        explanation TEXT NOT NULL, evidence TEXT NOT NULL, checked_at TEXT NOT NULL,
        PRIMARY KEY(code,period,sha256));
    CREATE VIEW IF NOT EXISTS audited AS SELECT c.*,p.origin,p.status,p.explanation,
        p.evidence,p.checked_at FROM collected c JOIN pilot_checks p USING(code,period,sha256);
    """)


def store(db, key, raw, received):
    meta = FILES[key]
    if hashlib.sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError("Файл не відповідає джерелу")
    released = date.fromisoformat(meta["published_at"])
    if (released.isoformat() != meta["published_at"] or date.fromisoformat(received).isoformat() != received
            or not released <= date.fromisoformat(received) <= datetime.now(timezone.utc).date()):
        raise ValueError("Помилка хронології")
    source = meta["source"]
    old = db.execute("SELECT reference FROM sources WHERE source=?", (source,)).fetchone()
    if old is None:
        register_source(db, source, meta["url"])
    elif old[0] != meta["url"]:
        raise ValueError("Зміна адреси джерела")
    count = 0
    for period, value in aggregate(key, raw, *BOUNDS[key]).items():
        check_period(period, "M", released)
        fields = (key, period, format(value.normalize(), "f"), "млн м³", source,
                  meta["origin"], meta["url"], meta["published_at"], received, METHODS[key],
                  "низький" if key == "pipe" else "середній", meta["sha256"], "потребує перевірки")
        stored = db.execute("SELECT * FROM route_months WHERE series=? AND period=? AND source=?",
                            (key, period, source)).fetchone()
        if stored:
            if tuple(stored[:8] + stored[9:]) != fields[:8] + fields[9:]:
                raise ValueError("Суперечливий повтор, потрібен перегляд")
            continue
        db.execute("INSERT INTO route_months VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", fields)
        count += 1
    return count


def apply_checks(db):
    """Прив’язує ручну звірку лише до конкретних версій восьми записів."""
    files = {**PILOT, **FILES}
    by_hash = {item["sha256"]: item for item in PILOT.values()}
    with (DATA / "pilot_checks.csv").open(encoding="utf8") as stream:
        checks = list(csv.DictReader(stream))
    if len({(r["code"], r["period"]) for r in checks}) != len(checks):
        raise ValueError("Повтор ручної звірки")
    for check in checks:
        meta = by_hash[check["sha256"]]
        evidence = files[check["evidence"]]
        observed = db.execute("""SELECT value,unit,url,published_at FROM collected
            WHERE code=:code AND period=:period AND sha256=:sha256""", check).fetchone()
        expected = (check["value"], check["unit"], meta["url"], meta["published_at"])
        if not observed or tuple(observed) != expected:
            raise ValueError("Немає відповідного запису. Спершу виконайте python -m src.collection")
        db.execute("""INSERT INTO pilot_checks VALUES
            (:code,:period,:sha256,:origin,:status,:explanation,:evidence,:checked_at)
            ON CONFLICT(code,period,sha256) DO NOTHING""",
            dict(check, origin=meta["origin"], evidence=evidence["url"]))


def collect_routes(db, folder):
    prepare(db)
    failures = 0
    for key in METHODS:
        meta = FILES[key]
        try:
            raw, received = fetch(meta, folder)
            with db:
                count = store(db, key, raw, received)
            result = f"Нових записів — {count}"
        except (ValueError, OSError, sqlite3.Error, InvalidOperation, csv.Error) as exc:
            failures += 1
            result = f"Помилка — {exc}"
        with db:
            db.execute("INSERT INTO downloads(source,url,sha256,result) VALUES(?,?,?,?)",
                       (meta["source"], meta["url"], meta["sha256"], result))
        print(meta["source"], result)
    return failures


if __name__ == "__main__":
    with closing(connect(DATA / "pilot.sqlite3")) as db:
        failures = collect_routes(db, DATA / "raw" / "collection")
        with db:
            apply_checks(db)
        raise SystemExit(bool(failures))
