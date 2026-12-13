"""Роздрібні ціни, обсяги продажів і повідомлення про затримки виплат."""

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

from consumer import number, read

ROOT = Path(__file__).resolve().parent
APRIL = "https://checkindex.ru/issledovaniya/okroshki-chas/"
JUNE = "https://checkindex.ru/issledovaniya/okroshka-indeks-nabiraet/"


def change(value):
    if number(value) < -100:
        raise ValueError(value)
    return f"{Decimal(value):+}%"


def link(published, url):
    date.fromisoformat(published)
    if not url.startswith("https://"):
        raise ValueError(url)
    return f"[{published}]({url})"


def main(out=ROOT / "reports", data=ROOT / "data"):
    prices, volume, pay, records = [], [], [], []
    fields = "item unit mean_2025_04_15_28_rub yoy_2025_pct median_2026_06_01_15_rub yoy_2026_pct"
    for item, unit, mean, first, median, second in read(data / "food_prices.csv", fields):
        if min(number(mean), number(median)) <= 0:
            raise ValueError(item)
        prices.append(f"| {item}, {unit} | {mean} | {change(first)} | {median} | {change(second)} |")
        records.extend([
            ["mean", item, unit, "2025-04-15/2025-04-28", mean, first, "2025-05-05", APRIL],
            ["median", item, unit, "2026-06-01/2026-06-15", median, second, "2026-06-23", JUNE]])
    # Дві медіани одного й того самого часового вікна з червневого випуску.
    base, current = 1127, 1235
    delta = current - base
    growth = f"{Decimal(delta) * 100 / base:.2f}"
    for year, price, pct in [(2025, base, ""), (2026, current, growth)]:
        records.append(["median_set", "Набір для окрошки", "набір",
                        f"{year}-06-01/{year}-06-15", price, pct, "2026-06-23", JUNE])
    fields = "item period volume_yoy_pct money_yoy_pct provider published url"
    for item, period, qty, money, source, pub, url in read(data / "food_volume.csv", fields):
        volume.append(f"| {item} | {period} | {change(qty)} | {change(money) if money else '—'} "
                      f"| {source} {link(pub, url)} |")
    fields = "region employer period component evidence published url"
    for region, company, period, part, evidence, pub, url in read(data / "pay_delay.csv", fields):
        pay.append(f"### {company} · {region}\n\n{period}. {part}. {evidence} "
                   f"Публікація від {link(pub, url)}")
    out.mkdir(parents=True, exist_ok=True)
    with (out / "food_prices.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow("statistic item unit period rub yoy_pct published url".split())
        writer.writerows(records)
    with (out / "food_pay.md").open("w", encoding="utf-8") as stream:
        print(f"""# Продукти та затримки зарплат у РФ · 2025–2026

[Ціни CSV](food_prices.csv) · [Продажі CSV](../data/food_volume.csv) · [Свідчення CSV](../data/pay_delay.csv)

За 1–15 червня медіанна вартість набору для окрошки зросла з {base} руб.
у 2025 році до {current} руб. у 2026 році. Різниця становить {delta} руб.,
або {growth}% від бази 2025 року. CheckIndex округлює зміну до 10%.
Дані про продажі окремих категорій не встановлюють загального скорочення
продовольчого кошика. Зв’язок між цінами та затримками виплат не досліджено.

## Сім товарів із фіксованими одиницями

[CheckIndex, 05.05.2025]({APRIL}) наводить середні ціни 15–28 квітня 2025 року.
[CheckIndex, 23.06.2026]({JUNE}) наводить медіани 1–15 червня 2026 року
та обидві червневі вартості набору. Ціни в рублях. Кожен річний темп
стосується тих самих днів попереднього року за даними відповідного випуску.
Квітневі середні й червневі медіани напряму не зіставляємо.

| Продукт | Квітень 2025 | До 2024 | Червень 2026 | До 2025 |
|---|---:|---:|---:|---:|""", *prices, sep="\n", file=stream)
        print("""
Повний набір також містить кріп і зелену цибулю без фіксованої маси пучка.
Загальна медіана взята з публікації. Вона не є сумою семи наведених цін.
Це разова закупівля продуктів, тому FOOD_COST за місяць на особу не заповнено.

## Чи зменшився кошик

Зміна продажів до відповідного періоду попереднього року за повідомленнями
видання «Коммерсантъ». Тире означає відсутність значення в таблиці.

| Категорія | Період | Натуральний обсяг | Виторг | Джерело |
|---|---|---:|---:|---|""", *volume, sep="\n", file=stream)
        print("""
Nielsen охоплює понад 150 торговельних мереж. Продажі трьох видів батончиків
скоротилися. Водночас NTech фіксує зростання продажів молочної продукції
в іншому часовому вікні. Категорії можуть перетинатися, вибірки й періоди
різні. Зміни не додаємо. Без кількості чеків, маси упаковки та частоти
покупок ці дані не визначають розмір покупки чи споживання однієї родини.

## Затримки виплат за повідомленнями преси

Перші два випадки описують працівники. Третє повідомлення належить профспілці.
Подальше погашення боргів не встановлено. За цими свідченнями не визначаємо
суму заборгованості на кінець місяця WAGE_DUE або поширеність затримок у РФ.
""", *pay, sep="\n\n", file=stream)
        print("""
## Відтворення

Відкрийте food_pay.py в Pydroid 3 з кореня проєкту або виконайте python food_pay.py.
Потрібні сусідній consumer.py і три вхідні CSV у data. Підключення до мережі
та додаткові бібліотеки не потрібні.""", file=stream)


if __name__ == "__main__":
    main()
