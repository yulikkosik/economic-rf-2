"""Перевірка описів показників і запис спостережень через API першого етапу."""

import csv
import json
import re
import sys
from pathlib import Path

from .database import annual, save
from .trade import ACCESSION, COUNTRIES, check_shipment, evidence_status, partner_group, route
from .validate import finite_number, valid_period

PATH = Path(__file__).resolve().parents[1] / "data" / "catalog.csv"
FIELDS = "code category indicator meaning unit frequency geography sources checks".split()
CATEGORIES = {
    "activity", "prices", "budget", "industry", "agriculture", "households",
    "labour", "banking", "energy", "fuel", "trade", "sanctions", "transit", "regions",
}
GEOGRAPHY = {"РФ", "Регіон РФ", "Партнер або група", "Посередник"}
PARTNERS = {"ЄАЕС", "Інші пострадянські країни", "Далеке зарубіжжя"}
TRANSIT = {"REEXPORT", "ANOMALY", "VIOLATION"}


def load_catalog(path=PATH):
    """Повертає словник за кодом. Відхиляє неповний каталог."""
    result = {}
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="|", strict=True)
        if reader.fieldnames != FIELDS:
            raise ValueError("Некоректний заголовок каталогу")
        for row in reader:
            if None in row or any(not v or not v.strip() or v.strip() != v for v in row.values()):
                raise ValueError(f"Рядок {reader.line_num}. Перевірте поля й пробіли")
            code, category, geo = row["code"], row["category"], row["geography"]
            if not re.fullmatch("[A-Z][A-Z0-9_]*", code) or code in result:
                raise ValueError(f"Некоректний або повторний код {code}")
            if category not in CATEGORIES or row["frequency"] not in {"M", "Q", "Y"}:
                raise ValueError(f"{code} має невідому категорію або частоту")
            if (geo not in GEOGRAPHY or (category == "trade") != (geo == "Партнер або група")
                    or (category == "transit") != (geo == "Посередник")):
                raise ValueError(f"{code} має некоректне охоплення")
            sources = {s.strip() for s in row["sources"].split(";")}
            if "" in sources or len(sources) < 2:
                raise ValueError(f"{code} потребує двох різних кандидатів у джерела")
            result[code] = row
    if {r["category"] for r in result.values()} != CATEGORIES:
        raise ValueError("Каталог не охоплює всі напрями")
    if not TRANSIT <= {c for c, r in result.items() if r["category"] == "transit"}:
        raise ValueError("Відсутні окремі класи посередницької торгівлі")
    return result


def check_territory(geography, territory):
    """Перевіряє формат території. Членство країн перевіряють на дату операції."""
    if not isinstance(territory, str):
        raise ValueError("Потрібна територія")
    valid = {
        "РФ": territory == "РФ",
        "Регіон РФ": re.fullmatch("RU-[A-Z]{2,3}", territory),
        "Партнер або група": territory in PARTNERS or (territory != "RU" and territory in COUNTRIES),
        "Посередник": territory != "RU" and territory in COUNTRIES,
    }
    if not valid[geography]:
        raise ValueError(f"Неприпустима територія для охоплення «{geography}»")


def trade_methodology(method, shipments):
    """Кодує опис і склад поставок в одному полі methodology агрегованої оцінки."""
    required = {"origin", "dispatch", "transit", "destination", "hs",
                "quantity", "unit", "amount", "currency"}
    if not method.strip() or not shipments:
        raise ValueError("Потрібні методика та поставки")
    for entry in shipments:
        if not isinstance(entry, dict):
            raise ValueError("Очікується опис поставки")
        if any(not isinstance(entry.get(k), str) or not entry[k].strip() for k in required):
            raise ValueError("Неповний опис поставки")
        if "document" in entry and (not isinstance(entry["document"], str) or not entry["document"].strip()):
            raise ValueError("Пропустіть поле document, якщо посилання відсутнє")
        route(entry)
        if not re.fullmatch(r"[0-9]{6}", entry["hs"]):
            raise ValueError("Потрібен шестизначний код HS")
        if not all(finite_number(entry[k]) for k in ("quantity", "amount")):
            raise ValueError("Некоректний обсяг або вартість")
    return json.dumps({"method": method, "shipments": shipments}, ensure_ascii=False)


def checked_methodology(method, shipments, code, partner, period):
    """Зберігає окремі групи поставок, зокрема в період зміни членства."""
    if not isinstance(method, str) or not isinstance(shipments, list):
        raise ValueError("Потрібні методика та перелік поставок")
    details = json.loads(trade_methodology(method, shipments))
    groups = [check_shipment(entry, code, partner, period) for entry in shipments]
    for entry, group in zip(details["shipments"], groups):
        entry["group"] = group
    details["partner"] = partner
    details["group"] = groups[0] if len(set(groups)) == 1 else None
    return json.dumps(details, ensure_ascii=False)


def save_observation(db, catalog, row, *, previous=0, shipments=None, reviews=None):
    """Додає назву й одиницю за кодом і зберігає незалежну версію джерела."""
    item = catalog.get(row.get("code"))
    if item is None:
        raise ValueError("Невідомий код показника")
    data = dict(row)
    for field in ("indicator", "unit"):
        if data.setdefault(field, item[field]) != item[field]:
            raise ValueError(f"Поле {field} не відповідає каталогу")
    check_territory(item["geography"], data.get("territory"))
    quarterly = item["frequency"] == "Q"
    period = data.get("period")
    if not isinstance(period, str) or not (annual(period) or valid_period(period, quarterly=quarterly)):
        raise ValueError("Некоректний період")
    if not annual(period) and item["frequency"] == "Y":
        raise ValueError("Очікується рік")
    partner = data["territory"]
    detailed = item["category"] == "trade" and partner not in PARTNERS
    if (item["category"] == "transit" and shipments is None
            and isinstance(data.get("methodology"), str)
            and data["methodology"].lstrip().startswith("{")):
        payload = json.loads(data["methodology"])
        shipments = payload.get("shipments")
        data["methodology"] = payload.get("method")
    if detailed or (item["category"] == "transit" and shipments is not None):
        data["methodology"] = checked_methodology(
            data.get("methodology"), shipments, data["code"], partner, period
        )
        details = json.loads(data["methodology"])
        if reviews is None:
            reviews = [None] * len(shipments)
        if not isinstance(reviews, list) or len(reviews) != len(shipments):
            raise ValueError("Перевірки мають відповідати переліку поставок")
        details["evidence"] = [
            {"status": evidence_status(db, entry, data["source"], data["code"], review),
             "review": review}
            for entry, review in zip(shipments, reviews)
        ]
        data["methodology"] = json.dumps(details, ensure_ascii=False)
    elif shipments is not None or reviews is not None:
        raise ValueError("Для поставок укажіть конкретного торговельного партнера")
    elif partner == "ЄАЕС" and int(period[:4]) < ACCESSION["RU"].year:
        raise ValueError("ЄАЕС ще не існував у цей період")
    return save(db, data, previous=previous, quarterly=quarterly)


if __name__ == "__main__":
    try:
        catalog = load_catalog()
    except (ValueError, OSError, csv.Error) as error:
        sys.exit(f"Помилка каталогу. {error}")
    print(f"Показників — {len(catalog)}, напрямів — {len(CATEGORIES)}.")
