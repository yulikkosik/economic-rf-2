"""Дослідницькі таблиці. Запуск у Pydroid 3 без мережі."""

import csv
import re
from datetime import date
from pathlib import Path

from consumer import number

ROOT = Path(__file__).resolve().parent
FIELDS = "series period value unit scope source published url".split()
LABEL = {
    "closed": "Закриття", "opened": "Відкриття", "food_share": "Кафе та ресторани серед закриттів",
    "bankruptcy": "Визнання банкрутом", "consumer_90_count": "Споживчі понад 90 днів",
    "mortgage_90_count": "Іпотечні понад 90 днів", "reported_over": "Зі слів підрядника, понад",
    "reported_about": "Зі слів підрядника, близько", "scheduled": "Платіж за графіком до дати",
    "nonpayment": "Неплатежі контрагентів"}
CREDIT = {"consumer_90_count", "mortgage_90_count"}
SHARES = CREDIT | {"nonpayment", "food_share"}


def read(path):
    rows, seen = [], set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, []) != FIELDS:
            raise ValueError(path)
        for row in reader:
            code, period, raw, unit, scope, source, published, url = row
            key = code, period, scope
            if (key in seen or code not in LABEL or not all((scope, source, period))
                    or not url.startswith("https://")):
                raise ValueError(key)
            seen.add(key)
            if published:
                date.fromisoformat(published)
            elif code not in CREDIT:
                raise ValueError(key)
            if code in CREDIT:
                date.fromisoformat(period)
                page = 1 if code == "consumer_90_count" else 3
                if not url.endswith(f"/{period[5:7]}{period[:4]}_Banki.pdf#page={page}"):
                    raise ValueError(key)
            if code == "nonpayment" and not re.fullmatch(r"[0-9]{4}-Q[1-4]", period):
                raise ValueError(key)
            if code == "bankruptcy":
                valid = unit == "подія" and not raw
            elif code in SHARES:
                valid = unit == "%" and 0 <= number(raw) <= 100
            elif code in ("closed", "opened"):
                valid = unit == "точок" and raw.isdecimal()
            else:
                valid = unit == "млн руб." and number(raw) > 0
            if not valid:
                raise ValueError(key)
            rows.append(row)
    return rows


def differences(rows):
    groups, counts = {}, {}
    for code, period, raw, unit, scope, *_ in rows:
        if code in CREDIT or code == "nonpayment":
            groups.setdefault((code, scope), []).append((period, number(raw)))
        elif code in ("opened", "closed"):
            counts.setdefault((period, scope), {})[code] = int(raw)
    for (period, scope), values in counts.items():
        if len(values) == 2:
            yield ["net_openings", scope, period, period, values["opened"] - values["closed"], "точок"]
    for (code, scope), points in groups.items():
        points.sort()
        for (start, a), (end, b) in zip(points, points[1:]):
            yield [code, scope, start, end, b - a, "в. п."]


def main(out=ROOT / "reports", path=ROOT / "data/payment_risk.csv"):
    rows = read(path)
    changes = list(differences(rows))
    out.mkdir(parents=True, exist_ok=True)
    with (out / "payment_risk.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow("series scope start end difference unit".split())
        writer.writerows(changes)
    with (out / "payment_risk.md").open("w", encoding="utf-8") as stream:
        print("""# Платіжні ризики та закриття бізнесу у РФ · 2025–2026

[Спостереження](../data/payment_risk.csv) · [Розрахунки](payment_risk.csv)

## Зміни в межах зіставних груп

Для точок показано відкриття мінус закриття в межах одного огляду.
Для часток наведено різницю між сусідніми доступними спостереженнями
у відсоткових пунктах. Періоди між звітами не заповнено.

| Охоплення | Від | До | Різниця |
|---|---|---|---:|""", file=stream)
        for _, scope, start, end, value, unit in changes:
            print(f"| {scope} | {start} | {end} | {value:+} {unit} |", file=stream)
        print("""
## Спостереження та джерела

| Об'єкт | Період | Показник | Значення | Джерело та дата публікації |
|---|---|---|---:|---|""", file=stream)
        for code, period, raw, unit, scope, source, pub, url in rows:
            ref = source + (f" · {pub}" if pub else " · дата випуску невідома")
            amount = f"{raw} {unit}" if raw else "подія"
            print(f"| {scope} | {period} | {LABEL[code]} | {amount} | [{ref}]({url}) |", file=stream)
        print("""
## Як читати п’ять досліджень

1. **Закриття та банкрутства.** CMWP відстежує орендарів у Москві. За 2025 рік
   наведено зріз станом на грудень, за 2025–2026 — річний огляд ширшої групи
   вулиць. Зони можуть перетинатися. Переїзд чи зміна концепції теж можуть
   означати закриття точки. Два випадки банкрутства наведено за публікаціями
   преси. Завершення процедури «Хорс» у 2026 році повторно не рахуємо.
   Національну кількість CORP_FAILURES за такими прикладами не визначаємо.
2. **Споживчі кредити.** Сторінка 1 оглядів «Скоринг Бюро» показує частку
   за кількістю кредитів із простроченням понад 90 днів. Кредитні картки
   розглянуто у джерелі окремо. Дати у таблиці — кінець звітного місяця.
3. **Підрядники.** На будівництві СКІФу поблизу Новосибірська компанії
   назвали НГС оцінки невиплат з боку «УМИАТ». Видання бачило гарантійний
   лист із графіком для «СВ Трейд». На дату публікації платіж 12,5 млн руб.
   за словами підрядника не надійшов. Це частина графіка, тому її не додаємо
   до заявленої суми. Позовна вимога сама по собі не підтверджує залишок
   боргу. Пізніше погашення не перевірено. Відповідальність за ці суми
   не переносимо на інших учасників будівництва.
4. **Іпотека.** На сторінці 3 застосовано той самий поріг до іпотечних
   кредитів. Обидва кредитні ряди мають власні знаменники. Частки за
   кількістю непридатні для NPL_90 за сумою. Різниця між груднем і травнем
   охоплює п’ять місяців.
5. **Міжфірмові платежі.** РСПП вимірює частку опитаних компаній, які
   назвали неплатежі контрагентів проблемою. Невідомі суми, тривалість
   затримок і сталість вибірки. За IV квартал 2025 — I квартал 2026
   різницю обчислено за опублікованими рівнями, які не відтворюють
   зазначеного у випуску зниження на 8,1. За II–III квартали частки
   наведено в пресі з точністю до цілого відсотка.

Запуск у Pydroid 3 з кореня проєкту або python payment_risk.py.
Потрібні consumer.py та вхідний CSV. Мережа й додаткові пакети не потрібні.""", file=stream)


if __name__ == "__main__":
    main()
