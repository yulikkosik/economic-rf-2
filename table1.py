"""Таблиця №1. Запуск у Pydroid 3 з кореня проєкту, без мережі."""

import csv
import re
from decimal import Decimal
from pathlib import Path

from src.catalog import load_catalog

ROOT = Path(__file__).resolve().parent
GRID = tuple(f"{y}-Q{q}" for y in range(1991, 2022) for q in range(1, 5)) + tuple(
    f"{y}-{m:02}" for y in range(2022, 2027) for m in range(1, 13)
    if (y, m) <= (2026, 11)
)


def periods(freq):
    """Період спостереження → підпис колонки, де період завершується."""
    if freq == "M":
        return {p: p for p in GRID}
    if freq == "Q":
        return {p if "Q" in p else f"{p[:4]}-Q{int(p[-2:]) // 3}": p
                for p in GRID if "Q" in p or int(p[-2:]) % 3 == 0}
    if freq == "Y":
        return {p[:4]: p for p in GRID if p.endswith(("-Q4", "-12"))}
    raise ValueError(freq)


def research(path=ROOT / "data/history_steel.csv"):
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, strict=True):
            period, mt, url = row["period"], row["Russia_Mt"], row["url"]
            key = ("STEEL", period)
            if (None in row or key in result or period not in GRID or "Q" in period
                    or not re.fullmatch(r"[0-9]+\.[0-9]", mt or "")
                    or not (url or "").startswith("https://worldsteel.org/media/press-releases/")):
                raise ValueError(f"Перевірте рядок worldsteel за {period}")
            result[key] = str(int(Decimal(mt) * 1000))
    return result


def build(catalog, estimates, confirmed):
    """Одна серія на код. Підтвердження надходять окремо після перевірки."""
    for code, period in estimates.keys() | confirmed.keys():
        if code not in catalog or period not in periods(catalog[code]["frequency"]):
            raise ValueError((code, period))
        if catalog[code]["geography"] != "РФ":
            raise ValueError("Потрібна окрема серія за територією")
        for layer in (estimates, confirmed):
            if (code, period) in layer and not re.fullmatch(
                    r"-?[0-9]+(?:\.[0-9]+)?", str(layer[code, period])):
                raise ValueError((code, period))
    rows = []
    for code, info in catalog.items():
        freq = info["frequency"]
        slots = periods(freq)
        cells = {}
        accepted = 0
        for p, col in slots.items():
            key = (code, p)
            if key in confirmed:
                accepted += 1
                cells[col] = confirmed[key]
            elif key in estimates:
                cells[col] = estimates[key]
        n = len(slots)
        rows.append([code, info["indicator"], info["geography"], info["unit"], freq,
                     n, len(cells), f"{100 * len(cells) / n:.2f}", accepted,
                     f"{100 * accepted / n:.2f}", *(cells.get(p, "") for p in GRID)])
    return rows


def main(out=ROOT / "reports"):
    # Немає незалежно підтверджених записів цього зрізу.
    rows = build(load_catalog(), research(), {})
    out.mkdir(exist_ok=True, parents=True)
    with (out / "table1.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["code", "indicator", "geography", "unit", "frequency",
                         "expected", "filled", "filled_pct", "confirmed", "confirmed_pct", *GRID])
        writer.writerows(rows)
    with (out / "table1.md").open("w", encoding="utf-8") as stream:
        print("""# Таблиця №1 · Історія показників РФ до листопада 2026 року

[Таблиця CSV](table1.csv) · [Публікації worldsteel за місяцями](../data/history_steel.csv)

Відкрийте `table1.py` у Pydroid 3 або виконайте `python table1.py` з кореня проєкту.
Скрипт перезаписує обидва звіти без мережі. Змінюйте вхідні дані, а не звіт.

Усі внесені значення дослідницькі. World Steel Association оцінює виплавку сирої
сталі для Russia (e), окремо від регіональної суми. Беремо місячний обсяг із публікації
за відповідний період, млн т × 1000 = тис. т. Крок округлення становить
100 тис. т. Різні випуски можуть переглядати історію. Накопичені підсумки
не використано. Незалежного другого підтвердження немає. Походження всіх
вхідних даних асоціації не встановлено. Офіційні джерела РФ не залучалися.

У CSV перші 124 колонки часу є кварталами 1991–2021, наступні 59 є місяцями.
M має 183 позиції. Q має 143 завершені квартали, з 2022 року значення стоїть
у колонці останнього місяця кварталу. Y має 35 завершених років у Q4 або грудні.
Незавершені квартал і рік не враховані. Річні суми не розподіляються.
Порожньо означає відсутність даних або непридатний для частоти період.
Регіони, партнери та посередники не об'єднані в одну серію. Для них показано
лише календар часу без оцінки територіального охоплення.

Заповнення = 100 × кількість унікальних наявних періодів / очікувані періоди.
Підтвердження рахується окремо з тим самим знаменником. Нуль є значенням.

| Код | Показник | Частота | Є / очікується | Заповнено, % | Підтверджено, % |
|---|---|---|---:|---:|---:|""", file=stream)
        for row in rows:
            print(f"| {row[0]} | {row[1]} | {row[4]} | {row[6]} / {row[5]} | "
                  f"{row[7]} | {row[9]} |", file=stream)
    print(out / "table1.csv", out / "table1.md", sep="\n")


if __name__ == "__main__":
    main()
