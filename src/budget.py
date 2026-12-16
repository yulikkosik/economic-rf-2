"""Відтворення федерального бюджету в CSV без доступу до робочої бази."""

import csv
import io
import json
import re
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import unquote

from openpyxl import load_workbook

from .collection import DATA, fetch

SOURCES = json.loads((DATA / "budget_sources.json").read_text(encoding="utf8"))
PERIODS = [f"{2025+i//12}-{i%12+1:02}" for i in range(23)]
FIELDS = ("revenue", "spending", "balance")
MONTHS = "янв фев мар апр май июн июл авг сен окт ноя дек".split()
D = Decimal


def label(cell):
    if isinstance(cell, datetime) and cell.day == 1:
        return cell.strftime("%Y-%m"), ""
    match = re.fullmatch(r"([а-я]{3})\.(\d{2})\s+(\*{2,4})", str(cell))
    if not match:
        raise ValueError(f"Невідома дата {cell}")
    return f"20{match[2]}-{MONTHS.index(match[1])+1:02}", match[3]


def read_months(raw):
    with closing(load_workbook(io.BytesIO(raw), read_only=True, data_only=True)) as book:
        sheet = book["месяц"]
        rows = list(sheet.values)
    if (rows[0][1] != "Приложение 3.3" or rows[1][1] !=
            "Краткая информация об исполнении федерального бюджета (млрд руб., накопленным итогом с начала года)"):
        raise ValueError("Невідомі одиниці, охоплення або тип підсумку")
    if [rows[i-1][1] for i in (5,19,35)] != ["Доходы, всего","Расходы, всего","Дефицит (-)/Профицит (+)"]:
        raise ValueError("Змінено структуру показників")
    result = {}
    for column in range(170, len(rows[2])):
        period, note = label(rows[2][column])
        if period != PERIODS[column-170] or period in result:
            raise ValueError("Зміщення, пропуск або повтор місяця")
        amounts = tuple(D(str(rows[i-1][column])) for i in (5,19,35))
        result[period] = amounts, note
    if list(result) != PERIODS[:21] or result["2026-09"][1] != "**":
        raise ValueError("Інше покриття редакції")
    return result


def derive(totals):
    monthly = {}
    for period in PERIODS:
        if period not in totals:
            continue
        values, _ = totals[period]
        if (not all(v.is_finite() for v in values) or min(values[:2]) < 0
                or abs(values[0]-values[1]-values[2]) > D("0.000001")):
            raise ValueError(f"Хибний накопичений підсумок {period}")
        if period.endswith("-01"):
            monthly[period] = values
        else:
            previous = f"{period[:4]}-{int(period[5:])-1:02}"
            if previous not in totals:
                continue
            monthly[period] = tuple(x-y for x,y in zip(values,totals[previous][0]))
        a,b,s = monthly[period]
        if min(a,b) < 0 or abs(a-b-s) > D("0.000002"):
            raise ValueError(f"Перевірити місячні суми {period}")
    return monthly


def fmt(v):
    return str(v.quantize(D(".001"), rounding=ROUND_HALF_UP))


def reference(raw, totals):
    page = raw["page"].decode()
    path = unquote(SOURCES["month"]["original"]).removeprefix("https://minfin.gov.ru")
    start = page.index("09.10.2026", page.index("id_4=80042-"))
    if path not in page[start:start+1500]:
        raise ValueError("Не підтверджено дату та шлях книги")
    annual, = [r for r in csv.DictReader(line for line in raw["annual"].decode().splitlines()
                                         if not line.startswith("#")) if r["year"] == "2025"]
    for field, amount in zip(("revenue_bn_rub","expenditure_bn_rub","balance_bn_rub"), totals["2025-12"][0]):
        if abs(D(annual[field])-amount) > D("0.05"):
            raise ValueError("Розбіжність із річною таблицею")


def revisions(raw, totals, monthly):
    with (DATA/"budget_readings.csv").open(encoding="utf8") as f:
        readings = list(csv.DictReader(f))
    for r in readings:
        source = SOURCES[r["source"]]
        text = raw[r["source"]].decode()
        period = r["period"]
        if (r["excerpt"] not in text or source["original"] not in text or
                f'date: "{source["published_at"]}T' not in text or
                not period < source["published_at"][:7] or r["basis"] not in ("month","ytd")):
            raise ValueError(f"Не збігається посилання, дата або цитата {r}")
        earlier = D(r["amount_bn"])
        step = D(r["precision_bn"])
        number = re.search(r"[0-9][0-9 ]*(?:,[0-9]+)?",r["excerpt"])[0].replace(" ","").replace(",",".")
        scale = 1000 if "трлн" in r["excerpt"] else 1
        signed = D(number)*scale*(-1 if r["indicator"] == "balance" else 1)
        if signed != earlier or step != D(1).scaleb(D(number).as_tuple().exponent)*scale:
            raise ValueError("Сума або точність не відповідає уривку")
        values = totals[period][0] if r["basis"] == "ytd" else monthly[period]
        current = values[FIELDS.index(r["indicator"])]
        diff = current-earlier
        yield [period,r["basis"],r["indicator"],r["source"],source["published_at"],earlier,step,
               fmt(current),fmt(diff),"у межах округлення" if abs(diff)<=step/2 else "розбіжність",source["original"]]


def write(path, rows):
    with path.open("w",encoding="utf8",newline="") as f:
        csv.writer(f,lineterminator="\n").writerows(rows)


def build(cache, output):
    raw = {key:fetch(meta,cache)[0] for key,meta in SOURCES.items()}
    totals = read_months(raw["month"])
    monthly = derive(totals)
    reference(raw,totals)
    checks = list(revisions(raw,totals,monthly))
    source = SOURCES["month"]
    output.mkdir(exist_ok=True,parents=True)
    for basis, values in (("month",monthly),("ytd",{p:v[0] for p,v in totals.items()})):
        rows = [["period",*FIELDS,"unit","source","published_at","retrieved_at","sha256","note",
                 "confidence","status"]]
        for p in PERIODS:
            if p not in values:
                rows.append([p,*[""]*(len(rows[0])-2),"немає даних"])
                continue
            rows.append([p,*map(fmt,values[p]),"млрд руб.",source["url"],source["published_at"],
                         source["retrieved_at"],source["sha256"],totals[p][1],"низький","потребує перевірки"])
        write(output/f"budget_{basis}.csv",rows)
    write(output/"budget_comparison.csv",[
        ["period","basis","indicator","source","article_date","earlier_bn","rounding_step_bn",
         "october_edition_bn","delta_bn","comparison","article_url"],*checks])
    print(f"Місяців {len(monthly)}, зіставлень {len(checks)}")


if __name__ == "__main__":
    build(DATA/"raw"/"collection", DATA.parent/"reports")
