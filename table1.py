"""Таблиця №1. Запуск у Pydroid 3 з кореня проєкту, без мережі."""

import csv
import re
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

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


MONTHS = ("january february march april may june july august september october "
          "november december").split()
BASE = "https://worldsteel.org/"


def source_url(period):
    """Точна адреса випуску з урахуванням архівних PDF і грудневих підсумків."""
    year, month = map(int, period.split("-"))
    name = MONTHS[month - 1]
    if year in (2015, 2016):
        return f"{BASE}wp-content/uploads/Steel-Statistical-Yearbook-{year + 1}.pdf#page=33"
    if period == "2017-08":
        return "https://www.jisf.or.jp/data/iisi/documents/worldsteel_2017_088.pdf#page=1"
    if year == 2017 and month in (2, 3, 4, 5, 9, 11, 12):
        filename = quote(f"2017年{month}月全球粗钢产量数据表.pdf")
        page = "#page=4" if month == 12 else ""
        return f"{BASE}wp-content/uploads/{filename}{page}"
    if period == "2018-05":
        return "https://www.jisf.or.jp/data/iisi/documents/worldsteel_2018_05.pdf#page=1"
    if 2017 <= year <= 2019:
        if period == "2019-10":
            return (BASE + "wp-content/uploads/Press-release-%E2%80%93-"
                    "October-2019-crude-steel-production.pdf#page=3")
        suffix = "?x98447=#page=1" if period == "2019-07" else ""
        return f"{BASE}wp-content/uploads/{name.title()}-{year}-steel-production-data-table.pdf{suffix}"
    if year == 2020:
        prefix = "crude-" if month in (10, 12) else ""
        return f"{BASE}wp-content/uploads/{name.title()}-2020-{prefix}steel-production-data-table.pdf"
    if year == 2021 and month < 12:
        prefix = "" if month in (1, 11) else "Press-release-%E2%80%93-"
        suffix = {1: "-production-data-table", 9: "", 11: "-production-press-release"}
        slug = f"{prefix}{name.title()}-2021-crude-steel{suffix.get(month, '-production')}"
        return f"{BASE}wp-content/uploads/{slug}.pdf"
    slug = f"{name}-{year}-crude-steel-production"
    if period == "2022-04":
        slug += "-copy"
    if month == 12:
        slug += ("-2025-global-crude-steel-production" if year == 2025
                 else f"-and-{year}-global-totals")
    return f"{BASE}media/press-releases/{year + (month == 12)}/{slug}/"


def research(path=ROOT / "data/history_steel.csv"):
    monthly = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != ["period", "Russia_Mt", "url"]:
            raise ValueError("Невірний заголовок worldsteel")
        for row in reader:
            period, mt, url = row["period"], row["Russia_Mt"], row["url"]
            if (None in row or period in monthly
                    or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", period or "")
                    or not "1991-01" <= period <= GRID[-1]
                    or not re.fullmatch(r"[0-9]+\.[0-9]{3}" if "2015" <= period[:4] <= "2020"
                                        else r"[0-9]+\.[0-9]", mt or "")
                    or url != source_url(period)):
                raise ValueError(f"Перевірте рядок worldsteel за {period}")
            monthly[period] = int(Decimal(mt) * 1000)
    result = {}
    for period in GRID:
        if "Q" in period:
            end = 3 * int(period[-1])
            months = [f"{period[:4]}-{m:02}" for m in range(end - 2, end + 1)]
        else:
            months = [period]
        if all(m in monthly for m in months):
            result["STEEL", period] = str(sum(monthly[m] for m in months))
    return result


def coverage(columns, cells, accepted):
    total = len(columns)
    filled = len(columns.intersection(cells))
    count = len(columns.intersection(accepted))
    return [total, filled, f"{100 * filled / total:.2f}", count, f"{100 * count / total:.2f}"]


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
        accepted = set()
        for p, col in slots.items():
            key = (code, p)
            if key in confirmed:
                accepted.add(col)
                cells[col] = confirmed[key]
            elif key in estimates:
                cells[col] = estimates[key]
        columns = set(slots.values())
        before = {c for c in columns if c[:4] < "2022"}
        rows.append([code, info["indicator"], info["geography"], info["unit"], freq,
                     *coverage(columns, cells, accepted),
                     *(cells.get(p, "") for p in GRID),
                     *coverage(before, cells, accepted),
                     *coverage(columns - before, cells, accepted)])
    return rows


def grain(path=ROOT / "data/history_grain.csv"):
    """Лише річні оцінки чистої ваги в межах РФ з однаковим складом культур."""
    from datetime import date
    values, notes, seen = {}, [], set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, []) != "year published IKAR_Mt status weight territory crops url".split():
            raise ValueError("Перевірте заголовок ІКАР")
        for year, published, mt, status, weight, territory, crops, url in reader:
            date.fromisoformat(published)
            if (year in seen or year not in periods("Y") or year < "2022"
                    or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", mt)
                    or not url.startswith("https://")):
                raise ValueError(f"Перевірте дані ІКАР за {year}")
            seen.add(year)
            if (status, weight, territory, crops) == ("estimate", "clean", "RF", "cereals"):
                values["GRAIN", year] = format(Decimal(mt) * 1000, "f")
            notes.append((year, published, mt, status, weight, territory, crops, url))
    return values, notes


def grain_index(values, year):
    base = Decimal(values.get(("GRAIN", "2022"), "0"))
    current = values.get(("GRAIN", year))
    if not base or current is None:
        return ""
    return f"{Decimal(current) * 100 / base:.2f}"


def grain_report(out, values, notes):
    with (out / "grain.md").open("w", encoding="utf-8") as stream:
        print("""# Збір зерна РФ за 2022–2025 роки

[Дані ІКАР](../data/history_grain.csv) · [Таблиця №1](table1.md)

Дати посилань — дати публікацій, а рік у першій колонці — рік урожаю.
Взято лише оцінки приватного ІКАР, наведені у ЗМІ. Офіційні цифри зі статей
не використовувалися. Незалежність первинних даних ІКАР не встановлена.

| Рік | Публікація | ІКАР, млн т | Статус | Вага | Межі | Культури | GRAIN, тис. т | 2022 = 100% |
|---|---|---:|---|---|---|---|---:|---:|""", file=stream)
        labels = {"estimate": "оцінка", "forecast": "прогноз", "approximate": "орієнтир",
                  "clean": "чиста", "unknown": "не уточнено", "RF": "РФ",
                  "cereals": "зернові", "including_pulses": "із зернобобовими"}
        for year, published, mt, status, weight, territory, crops, url in notes:
            details = " | ".join(labels.get(x, x) for x in (status, weight, territory, crops))
            amount = values.get(("GRAIN", year), "—")
            index = grain_index(values, year) or "—"
            print(f"| {year} | [{published}]({url}) | {mt} | {details} | {amount} | {index} |",
                  file=stream)
        print("""
Для GRAIN потрібна оцінка зернових після очищення без окупованих територій
України, зокрема Криму. Назва країни у статті не встановлює цих меж.
Не переносимо ознаки ваги чи території з інших оцінок у тій самій статті.
За 2024 рік використано прогноз ІКАР, який можна розпізнати за компонентом
81,8 млн т пшениці, а не схожу за величиною оцінку іншого аналітика.
За 2025 рік 139 млн т — наближене значення із зернобобовими.

Індекс = 100 × GRAIN року / GRAIN 2022. Без зіставної ненульової бази
вся колонка індексу порожня. Тире означає брак зіставних даних.""", file=stream)


def main(out=ROOT / "reports"):
    # Немає незалежно підтверджених записів цього зрізу.
    values, notes = grain()
    rows = build(load_catalog(), {**research(), **values}, {})
    out.mkdir(exist_ok=True, parents=True)
    grain_report(out, values, notes)
    with (out / "table1.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        fields = ["expected", "filled", "filled_pct", "confirmed", "confirmed_pct"]
        split = [f"{field}_{era}" for era in ("before_2022", "since_2022") for field in fields]
        writer.writerow(["code", "indicator", "geography", "unit", "frequency",
                         *fields, *GRID, *split])
        writer.writerows(rows)
    with (out / "table1.md").open("w", encoding="utf-8") as stream:
        print(f"""# Таблиця №1 · Історія показників РФ до листопада 2026 року

[Зерно та індекс до 2022 року](grain.md) · [Таблиця CSV](table1.csv) · [Публікації worldsteel за місяцями](../data/history_steel.csv)

Відкрийте `table1.py` у Pydroid 3 або виконайте `python table1.py` з кореня проєкту.
Скрипт перезаписує звіти без мережі. Змінюйте вхідні дані, а не звіт.

Усі внесені значення дослідницькі. World Steel Association публікує дані
про виплавку сирої сталі для Russia (俄罗斯) окремо від регіональної суми.
Позначка e означає оцінку. Беремо місячний обсяг із публікації
за відповідний період, млн т × 1000 = тис. т. За 2015–2020 роки у PDF наведено тис. т,
тому в CSV збережено три знаки після крапки в млн т. Від 2021 року крок
округлення вхідних даних становить 100 тис. т. Різні випуски можуть переглядати історію. Накопичені підсумки
не використано. Незалежного другого підтвердження немає. Походження всіх
вхідних даних асоціації не встановлено. Офіційні джерела РФ не залучалися.

Для 2015–2021 років квартал є сумою трьох місячних значень.
З 2017 року кожен місяць взято з окремого випуску. Якщо хоча б одного місяця бракує, квартал порожній.
Через перегляди суми можуть відрізнятися від пізніших річних підсумків.

**2015 рік — ретроспективний ряд.** Усі місяці взято з рядка Russia у
[Steel Statistical Yearbook 2016, таблиця 10, с. 29]({source_url("2015-01")}).
Сума місяців (70 900 тис. т) на 2 тис. т перевищує надрукований підсумок
(70 898 тис. т). Причину розбіжності не встановлено. Місячні значення збережено.
У [передруку грудневого випуску, с. 3](https://eurosiderscalo.com/wp-content/uploads/2016/02/k2_attachments_2015_Crude_Steel_Production_Statistics_Tables.pdf#page=3)
за грудень наведено 5 950 тис. т проти 5 753 у щорічнику. Накопичений підсумок
71 114 тис. т на 214 тис. т вищий за суму місяців щорічника. Передрук не є
незалежним підтвердженням. Дані щорічника непридатні для прогнозів станом
на дати до його публікації.

**2016 рік — ретроспективний ряд.** Повний комплект первинних місячних
випусків не вдалося перевірити. Усі 12 місяців взято з рядка Russia у
[Steel Statistical Yearbook 2017, таблиця 10, с. 29]({source_url("2016-01")}).
Сума місяців збігається з річним підсумком щорічника (70 453 тис. т).
У [грудневому випуску, с. 3](https://worldsteel.org/wp-content/uploads/2016-crude-steel-production-data-table.pdf?x65430=#page=3)
за рік наведено 70 800 тис. т, за грудень — 6 213 тис. т проти 6 190 у щорічнику.
Річну різницю 347 тис. т не розподілено. Дані щорічника не можна використовувати
для прогнозів станом на дати до його публікації.

За 2017 рік сума місячних значень становить 70 849 тис. т.
На [сторінці 4 грудневого випуску]({source_url("2017-12")})
накопичений підсумок становить 71 340 тис. т. Різницю 491 тис. т між кварталами
не розподілено. У січні та квітні–червні рядок РФ опубліковано без позначки e.
За серпень взято 5 600 тис. т зі [сторінки 1 таблиці worldsteel в архіві JISF]({source_url("2017-08")}).

За 2018 рік сума місячних оцінок становить 70 750 тис. т.
У [грудневому випуску](https://worldsteel.org/wp-content/uploads/December-2018-steel-production-data-table.pdf)
накопичений підсумок становить 71 680 тис. т. Різницю 930 тис. т між кварталами
не розподілено. Оцінку за травень (6 230 тис. т) взято зі сторінки 1
[таблиці worldsteel від 25 червня 2018 року](https://www.jisf.or.jp/data/iisi/documents/worldsteel_2018_05.pdf#page=1)
в архіві Японської федерації сталі (JISF).

За 2019 рік сума 12 первинних місячних оцінок становить 69 480 тис. т.
У [грудневому випуску](https://worldsteel.org/wp-content/uploads/December-2019-steel-production-data-table.pdf)
накопичений підсумок вищий на 2 090 тис. т і становить 71 570 тис. т.
Порівняльні колонки випусків 2020 року не використовуємо.

За 2020 рік сума місячних оцінок становить 68 990 тис. т. У грудневому
[випуску](https://worldsteel.org/wp-content/uploads/December-2020-crude-steel-production-data-table.pdf)
накопичений підсумок за рік становить 73 400 тис. т. Різницю 4 410 тис. т
між кварталами не розподіляємо.
Скрипт перевіряє адресу джерела без доступу до сайту. За 2015 і 2016 роки
адреса однакова для всіх місяців відповідного року. Грудневі огляди виходять у січні наступного року.

У CSV перші 124 колонки часу є кварталами 1991–2021, наступні 59 є місяцями.
M має 183 позиції. Q має 143 завершені квартали, з 2022 року значення стоїть
у колонці останнього місяця кварталу. Y має 35 завершених років у Q4 або грудні.
Незавершені квартал і рік не враховані. Річні суми не розподіляються.
Порожньо означає відсутність даних або непридатний для частоти період.
Регіони, партнери та посередники не об'єднані в одну серію. Для них показано
лише календар часу без оцінки територіального охоплення.

Заповнення = 100 × кількість унікальних наявних періодів / очікувані періоди.
Підтвердження рахується окремо з тим самим знаменником. Нуль є значенням.

Останні десять полів CSV повторюють розрахунок для 1991–2021 і від січня 2022.
В останніх двох колонках нижче наведено наявні / очікувані періоди та відсоток.

| Код | Показник | Частота | Є / очікується | Заповнено, % | Підтверджено, % | 1991–2021 | 2022–11.2026 |
|---|---|---|---:|---:|---:|---:|---:|""", file=stream)
        for row in rows:
            print(f"| {row[0]} | {row[1]} | {row[4]} | {row[6]} / {row[5]} | "
                  f"{row[7]} | {row[9]} | {row[-9]}/{row[-10]} ({row[-8]}%) | "
                  f"{row[-4]}/{row[-5]} ({row[-3]}%) |", file=stream)
    print(out / "table1.csv", out / "table1.md", sep="\n")


if __name__ == "__main__":
    main()
