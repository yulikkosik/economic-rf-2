"""Дослідження споживчого ринку. Запуск у Pydroid 3 без мережі."""

import csv
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NIELSEN = ("https://cdn1.tenchat.ru/static/vbc-gostinder/2026-02-09/"
           "18c2a057-6277-43b9-8996-94fe5ee08936.pdf")


def read(path, headers):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, []) != headers.split():
            raise ValueError(path)
        seen = set()
        for row in reader:
            if not row or not row[0] or row[0] in seen:
                raise ValueError(row)
            seen.add(row[0])
            yield row


def number(raw):
    if not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", raw):
        raise ValueError(raw)
    return Decimal(raw)


def calculate(data):
    records = []
    prices = []
    packs = []
    for period, published, raw, url in read(data / "consumer_panel.csv",
                                            "period published romir_2019_01 url"):
        month = date.fromisoformat(period + "-01")
        value = number(raw)
        if (date.fromisoformat(published).replace(day=1) <= month or value <= 0
                or not url.startswith("https://romir.ru/feed/")):
            raise ValueError(period)
        power = f"{10000 / value:.2f}"
        for series, level in (("ROMIR_FMCG", raw), ("FIXED_SUM", power)):
            records.append([series, period, "2019-01", "РФ, панель", "index", level, published, url])
        prices.append(f"| {period} | {raw} | {power} | [{published}]({url}) |")
    for region, audit, chains in read(data / "consumer_packs.csv", "region audit_pct chains_pct"):
        for series, pct in (("PACKS_AUDIT", audit), ("PACKS_CHAINS", chains)):
            if number(pct) < -100:
                raise ValueError(pct)
            records.append([series, "2025", "2024", region, "pct_change", pct,
                            "2026-02", NIELSEN + "#page=7"])
        packs.append(f"| {region} | {audit} | {chains} |")
    return records, prices, packs


def main(out=ROOT / "reports", data=ROOT / "data"):
    records, prices, packs = calculate(data)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "consumer.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow("series period base territory unit value published url".split())
        writer.writerows(records)
    with (out / "consumer.md").open("w", encoding="utf-8") as stream:
        print("""# Ціни, купівельна спроможність фіксованої суми та обсяг покупок

[Усі результати у CSV](consumer.csv) · [Рівні цін](../data/consumer_panel.csv) · [Упаковки](../data/consumer_packs.csv)

## РОМІР · товари повсякденного попиту

Січень 2019 = 100 для обох колонок. ROMIR_FMCG — опублікований рівень
дефлятора за покупками учасників панелі. FIXED_SUM = 10 000 / ROMIR_FMCG.
Це відносний обсяг товарів, доступний за незмінну номінальну суму за умови
зміни цін за цим індексом. Округлено до сотих після ділення.

| Місяць | Ціни | Фіксована сума | Випуск РОМІР |
|---|---:|---:|---|""", *prices, sep="\n", file=stream)
        print(f"""
Вересневий огляд описує 15 тисяч домогосподарств у 240 населених пунктах.
У червневому випуску є суперечність — в одному реченні згадано квітень.
Червень визначено за заголовком, підписом даних і порівнянням із червнем
попереднього року. Рівень 222,3 узгоджується з травневим 220,6 + 1,7 пункту.

## Nielsen · кількість проданих упаковок

[Огляд за лютий 2026 року, с. 7]({NIELSEN}#page=7). Зміна за весь 2025 рік
до 2024 року у відсотках. PACKS_AUDIT охоплює мережі та традиційну торгівлю,
PACKS_CHAINS — тільки мережі. Ці групи перетинаються. Онлайн-продажі
не включені. Упаковки можуть мати різну масу. Регіональні темпи без ваг
не дають загального темпу РФ. Це річний зріз, місячні дані не відновлювали.

| Регіон Nielsen | Увесь офлайн, % | Мережі, % |
|---|---:|---:|""", *packs, sep="\n", file=stream)
        print(f"""
[Окреме порівняння всіх каналів, с. 5]({NIELSEN}#page=5)

| Рік до попереднього | Номінальні продажі, % | Внесок попиту, в. п. | Внесок цін, в. п. |
|---|---:|---:|---:|
| 2024 | 14,9 | 5,6 | 9,4 |
| 2025 | 11,7 | 0,8 | 11,0 |

Внески показують складові номінального зростання. Округлення дає розбіжність
0,1 в. п. Ці внески не використано як темпи зміни цін чи фізичного обсягу.

## Межі застосування

Джерела — публікації приватних панелей. Точні територіальні межі та сталість
вибірок не перевірені. У таблиці №1 три місячні показники лишаються окремими.

- CPI_YOY потребує річної зміни зваженого споживчого кошика. Тут обмежений набір товарів і базисний індекс.
- BUY_POWER потребує доходу особи й вартості фіксованого продуктового кошика. Індекс фіксованої суми не містить доходу.
- RETAIL_REAL потребує річної зміни місячних роздрібних витрат у сталих цінах. Кількість упаковок цього не вимірює.

Відкрийте consumer.py в Pydroid 3 або виконайте python consumer.py з кореня
проєкту. Обидва звіти відтворюються без мережі та додаткових бібліотек.""", file=stream)


if __name__ == "__main__":
    main()
