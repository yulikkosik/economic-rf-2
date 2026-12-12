"""Перевірка структури оброблених даних у форматі CSV."""

import csv
import re
import sys
from datetime import date
from decimal import Decimal, InvalidOperation

FIELDS = ["indicator", "period", "value", "unit", "source", "retrieved_at", "confidence"]


def valid_period(period: str, *, quarterly=False) -> bool:
    """Перевіряє період з урахуванням зміни частоти у 2022 році."""
    if not re.fullmatch(r"[0-9]{4}-(Q[1-4]|0[1-9]|1[0-2])", period):
        return False
    year = int(period[:4])
    if period[5] == "Q":
        return year >= 1991 and (quarterly or year <= 2021)
    return not quarterly and year >= 2022


def finite_number(value: str) -> bool:
    """Перевіряє десятковий запис без роздільників груп цифр."""
    if not isinstance(value, str) or "_" in value:
        return False
    try:
        return Decimal(value).is_finite()
    except InvalidOperation:
        return False


def validate_row(row: dict, *, quarterly=False) -> None:
    """Відхиляє неповний запис або некоректне значення."""
    if None in row:
        raise ValueError("Зайві значення в рядку")
    for field in FIELDS:
        if not (row.get(field) or "").strip():
            raise ValueError(f"Не заповнено поле {field}")
    if not valid_period(row["period"], quarterly=quarterly):
        raise ValueError("Неприпустимий період")
    if not finite_number(row["value"]):
        raise ValueError("Потрібне скінченне десяткове число")
    received = row["retrieved_at"]
    try:
        if date.fromisoformat(received).isoformat() != received:
            raise ValueError
    except ValueError:
        raise ValueError("Потрібна календарна дата у форматі РРРР-ММ-ДД") from None
    if row["confidence"] not in {"високий", "середній", "низький"}:
        raise ValueError("Невідомий рівень достовірності")


def validate_csv(path: str) -> int:
    """Повертає кількість записів. Шаблон може містити лише заголовок."""
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != FIELDS:
            raise ValueError("Назви або порядок стовпців відрізняються від шаблону")
        count = 0
        for row in reader:
            try:
                validate_row(row)
            except ValueError as error:
                raise ValueError(f"Рядок {reader.line_num}. {error}") from error
            count += 1
        return count


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Запуск командою python3 -m src.validate <файл.csv>")
    try:
        print(f"Структура коректна. Кількість записів — {validate_csv(sys.argv[1])}.")
    except (OSError, ValueError, csv.Error) as error:
        sys.exit(f"Помилка перевірки. {error}")
