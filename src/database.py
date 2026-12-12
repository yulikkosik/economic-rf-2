"""Сховище економічних спостережень і незмінних версій."""

import json
import sqlite3

from .trade import check_shipment, evidence_status
from datetime import date
from pathlib import Path

from .validate import finite_number, validate_row, valid_period

KEY = ("code", "territory", "source", "kind")
FIELDS = KEY + ("period", "indicator", "value", "unit", "published_at",
                "retrieved_at", "confidence", "methodology")


def annual(period):
    return len(period) == 4 and period.isascii() and period.isdecimal() and int(period) >= 1991


def valid_date(value):
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def connect(path):
    """Відкриває або створює базу. Транзакціями керує викликач."""
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA recursive_triggers = ON")
    db.create_function("valid_period_or_year", 1, lambda p: bool(p and (annual(p) or valid_period(p, quarterly="Q" in p))))
    db.create_function("valid_date", 1, valid_date)
    db.create_function("finite_number", 1, finite_number)
    db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
    return db


def register_source(db, source, reference):
    """Реєструє назву та посилання або бібліографічний опис."""
    if not source.strip() or not reference.strip():
        raise ValueError("Потрібні назва й опис джерела")
    db.execute("INSERT INTO sources VALUES (?, ?)", (source.strip(), reference.strip()))


def validate_evidence(db, data):
    """Захищає також прямий запис через save від непідтвердженої класифікації."""
    try:
        details = json.loads(data["methodology"])
        entries, evidence = details["shipments"], details["evidence"]
        if not entries or not isinstance(entries, list) or not isinstance(evidence, list):
            raise ValueError("Потрібні поставки та незалежні висновки")
        for entry, result in zip(entries, evidence, strict=True):
            check_shipment(entry, data["code"], data["territory"], data["period"])
            review = result["review"]
            if review is None:
                raise ValueError("Потрібне незалежне підтвердження кожної поставки")
            evidence_status(db, entry, data["source"], data["code"], review)
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as error:
        raise ValueError("Немає належних підтверджень поставки") from error


def save(db, row, *, previous=0, quarterly=False):
    """Додає запис або виправлення із зазначенням попередньої версії."""
    data = {}
    for field in FIELDS:
        value = row.get(field)
        if value is None or not str(value).strip():
            raise ValueError(f"Не заповнено поле {field}")
        data[field] = str(value).strip()
    if not annual(data["period"]):
        validate_row(data, quarterly=quarterly)
    if data["code"] in {"REEXPORT", "VIOLATION"}:
        validate_evidence(db, data)
    if previous:
        old = db.execute(
            "SELECT * FROM latest WHERE code=? AND territory=? AND source=? "
            "AND kind=? AND period=?", tuple(data[k] for k in (*KEY, "period"))
        ).fetchone()
        if old is None or old["revision"] != previous:
            raise ValueError("Невідповідна попередня версія")
        if all(old[k] == data[k] for k in FIELDS):
            raise ValueError("Версія не містить змін")
    db.execute(
        f"INSERT INTO history ({','.join(FIELDS)},revision) "
        f"VALUES ({','.join(':'+k for k in FIELDS)},:revision)",
        dict(data, revision=previous + 1),
    )
    return previous + 1


def missing_periods(db, *, code, territory, source, kind, start, end):
    """Повертає пропуски деталізованого ряду включно з межами."""
    quarterly = "Q" in end
    if (not valid_period(start, quarterly=quarterly)
            or not valid_period(end, quarterly=quarterly)
            or start > end):
        raise ValueError("Некоректні межі періоду")
    present = {r[0] for r in db.execute(
        "SELECT period FROM observations WHERE code=? AND territory=? AND source=? "
        "AND kind=? AND period BETWEEN ? AND ?", (code, territory, source, kind, start, end)
    )}
    gaps = []
    for year in range(int(start[:4]), int(end[:4]) + 1):
        use_quarters = quarterly or year < 2022
        for n in range(1, 5 if use_quarters else 13):
            period = f"{year}-Q{n}" if use_quarters else f"{year}-{n:02}"
            if start <= period <= end and period not in present:
                gaps.append(period)
    return gaps


if __name__ == "__main__":
    connect("data/economy.sqlite3").close()
    print("База data/economy.sqlite3 готова.")
