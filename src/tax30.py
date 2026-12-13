"""Перевірені окремі ряди податку на прибуток за підприємствами."""
import argparse
import csv
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from .selection import end, known, period_info
from .validate import finite_number

ROOT = Path(__file__).resolve().parents[1] / "data"
CODES = ("TAX_ACCRUED", "TAX_PAID")


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


def collect(rows, asof):
    if asof > date.today():
        raise ValueError("Майбутня дата зрізу")
    firms = {r["company"]: r["sector"] for r in read(ROOT / "tax30.csv")}
    if len(firms) != 30:
        raise ValueError("Перевірте склад вибірки")
    series = {}
    for r in rows:
        if (r["status"], r["independent"], r["kind"]) != ("підтверджено", "так", "факт"):
            continue
        published, received, reviewed = (date.fromisoformat(r[k]) for k in
                                         ("published_at", "retrieved_at", "verified_at"))
        if reviewed > asof:
            continue
        q = "Q" in r["period"]
        i, finish = period_info(r["period"], q)
        if (r["company"] not in firms or r["code"] not in CODES or r["territory"] != "РФ"
                or r["unit"] != "млн руб." or not finish <= published <= received <= reviewed
                or any(not r[k].strip() for k in ("source", "origin", "methodology"))
                or not finite_number(r["value"])):
            raise ValueError("Перевірте підприємство, показник, одиниці, дати й походження")
        key = (r["company"], r["code"], r["origin"], r["methodology"], q)
        versions = series.setdefault(key, {}).setdefault(i, [])
        if any(v[0] == reviewed for v in versions):
            raise ValueError("Неоднозначна редакція")
        versions.append((reviewed, Decimal(r["value"]), r))
        versions.sort()
    return firms, series


def label(index, q):
    last = end(index, q)
    return f"{last.year}-Q{last.month // 3}" if q else last.isoformat()[:7]


def forecast(data, q, issued, months):
    """Сезонний прогноз на окремий місяць або квартал."""
    year = 4 if q else 12
    origin = issued.year * year + (issued.month - 1) // (3 if q else 1)
    target = origin + months // (3 if q else 1)
    result = dict(months=months, period=label(target, q))
    history = {i: [(d, v) for d, v, _ in versions] for i, versions in data.items()}
    if any(known(history, i, issued) is None for i in range(origin - 2*year, origin)):
        return dict(result, status=f"Потрібно {2*year} послідовних завершених періодів")
    prediction = known(history, target-year, issued)
    result.update(prediction=prediction, baseline=label(target-year, q))
    if target not in data:
        return dict(result, status="Очікуємо факт")
    verified, actual, row = data[target][0]
    delta = prediction - actual
    result.update(status="Звірено", actual=actual, verified=verified, source=row["source"],
                  error=delta, absolute=abs(delta),
                  ape_pct=abs(delta/actual)*100 if actual else None)
    if delta:
        if (row.get("cause") or "").strip() and (row.get("evidence") or "").strip():
            result.update(cause=row["cause"], evidence=row["evidence"])
        else:
            result.update(cause="Причину не встановлено")
    return result


def report(rows, issued, asof):
    if issued > asof or issued.year < 2022:
        raise ValueError("Перевірте дату прогнозу")
    firms, series = collect(rows, asof)
    coverage = {name: dict(sector=sector, TAX_ACCRUED=0, TAX_PAID=0)
                for name, sector in firms.items()}
    results = []
    for (name, code, origin, method, q), data in sorted(series.items()):
        coverage[name][code] += 1
        results.append(dict(company=name, code=code, origin=origin, methodology=method,
                            frequency="Q" if q else "M", periods=len(data),
                            latest=label(max(data), q), value=data[max(data)][-1][1],
                            source=data[max(data)][-1][2]["source"],
                            forecasts=[forecast(data, q, issued, h) for h in (3, 6)]))
    return dict(issued=issued, asof=asof, unit="млн руб.", coverage=coverage, series=results,
                status="Є перевірені ряди" if results else "Немає підтверджених фактів")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("issued", type=date.fromisoformat)
    parser.add_argument("--asof", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    print(json.dumps(report(read(args.csv), args.issued, args.asof),
                     default=str, ensure_ascii=False, indent=2))
