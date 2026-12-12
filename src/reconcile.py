"""Окрема звірка двох звітів із чотирма закріпленими файлами."""

import csv
import re
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import TemporaryDirectory

from . import comparisons, routes
from .collection import check_period, fetch
from .database import connect


def compare(rows, expected):
    """Звіряє всі поля, крім дати повторного отримання файла."""
    def record(row):
        fields = dict(row)
        if None in fields or any(not (v or "").strip() for v in fields.values()):
            raise ValueError("Порожнє поле або зайвий стовпець")
        try:
            number = Decimal(fields["value"])
            if not number.is_finite() or number < 0 or "_" in fields["value"]:
                raise ValueError("Неприпустимий обсяг")
        except InvalidOperation as error:
            raise ValueError("Некоректне число") from error
        if "reporter" in fields and (fields["series"] not in ("FROM_RU", "TO_RU")
                or fields["reporter"] not in ("US", "IN") or fields["unit"] != comparisons.USD):
            raise ValueError("Неправильна торгова пара, напрям або одиниця")
        received = fields.pop("retrieved_at")
        day = date.fromisoformat(received)
        published = date.fromisoformat(fields["published_at"])
        if (published.isoformat() != fields["published_at"] or
                not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", fields["period"])):
            raise ValueError("Потрібні календарна дата та місячний період")
        check_period(fields["period"], "M", published)
        if (day.isoformat() != received or
                not published <= day <= datetime.now(timezone.utc).date()):
            raise ValueError("Помилкова дата отримання")
        return tuple(sorted(fields.items()))

    def index(entries):
        seen = set()
        result = Counter()
        for entry in entries:
            fields = dict(entry)
            identity = (fields.get("reporter"), fields.get("series"), fields["period"])
            if identity in seen:
                raise ValueError(f"Повтор місяця {identity}")
            seen.add(identity)
            result[record(fields)] += 1
        return result

    reference = index(expected)
    actual = index(rows)
    if not reference or actual != reference:
        diff = (reference - actual) + (actual - reference)
        labels = [(r.get("reporter", ""), r.get("series"), r.get("period"), r.get("value"))
                  for r in map(dict, list(diff)[:6])]
        raise ValueError(f"Розбіжності (спершу очікувані, потім зайві) {labels}")
    return sum(reference.values())


def reconcile(folder, reports):
    with closing(connect(":memory:")) as db:
        routes.prepare(db)
        comparisons.setup(db)
        for module, keys in ((routes, ("lng", "pipe")), (comparisons, ("india", "us"))):
            for key in keys:
                raw, received = fetch(module.FILES[key], folder)
                with db:
                    module.store(db, key, raw, received)
        for table in ("route_months", "mirror_months"):
            with (reports / (table + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
                rows = csv.DictReader(stream)
                cursor = db.execute("SELECT * FROM " + table)
                if rows.fieldnames != [field[0] for field in cursor.description]:
                    raise ValueError("Невідповідні заголовки " + table)
                print(table, compare(rows, cursor))
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Порушена цілісність тимчасової бази")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        reconcile(Path(tmp), Path(__file__).resolve().parents[1] / "reports")
