"""Окрема звірка двох звітів із чотирма закріпленими файлами."""

import csv
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from . import comparisons, routes
from .collection import fetch
from .database import connect


def compare(rows, expected):
    """Звіряє всі поля, крім дати повторного отримання файла."""
    def record(row):
        fields = dict(row)
        received = fields.pop("retrieved_at")
        day = date.fromisoformat(received)
        if (day.isoformat() != received or
                not date.fromisoformat(fields["published_at"]) <= day <= datetime.now(timezone.utc).date()):
            raise ValueError("Помилкова дата отримання")
        return tuple(sorted(fields.items()))

    reference = Counter(map(record, expected))
    if not reference or Counter(map(record, rows)) != reference:
        raise ValueError("Склад або вміст рядків не відповідає джерелам")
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
