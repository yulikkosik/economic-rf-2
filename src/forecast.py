"""Шість наступних повних місяців. Порівняння двох базових прогнозів."""
import argparse
import csv
from datetime import date
import json
from statistics import mean

from .selection import prepare, known, end

TARGETS = {"CPI_YOY": "%", "FED_REVENUE": "млн руб.", "FED_SPEND": "млн руб."}


def candidates(data, origin, horizon, cutoff):
    seasonal = known(data, origin + horizon - 12, cutoff)
    latest = next((v for i in range(origin, origin - 3, -1)
                   if (v := known(data, i, cutoff)) is not None), None)
    if seasonal is None or latest is None:
        return None
    return latest, seasonal


def predict(data, asof):
    origin = asof.year * 12 + asof.month - 1
    if any(known(data, i, asof) is None for i in range(origin - 24, origin)):
        raise ValueError("Потрібні 24 послідовні завершені місяці")
    result = []
    for h in range(1, 7):
        errors = []
        for t, versions in sorted(data.items()):
            if t >= origin or versions[0][0] > asof:
                continue
            last = end(t - h, False)
            cutoff = last.replace(day=min(asof.day, last.day))
            pair = candidates(data, t - h, h, cutoff)
            if pair is not None:
                errors.append(tuple(abs(v - versions[0][1]) for v in pair))
        future = candidates(data, origin, h, asof)
        if len(errors) < 12 or future is None:
            raise ValueError(f"Недостатньо історичних перевірок на горизонті {h}")
        scores = [mean(column) for column in zip(*errors)]
        best = int(scores[1] < scores[0])
        result.append(dict(period=end(origin+h, False).isoformat()[:7],
                           value=future[best], method=("останнє значення", "рік тому")[best],
                           trials=len(errors), mae_last=scores[0], mae_year=scores[1]))
    return result


def forecast(rows, asof):
    records = (r for r in rows if r["code"] in TARGETS and r["territory"] == "РФ"
               and r["kind"] == "факт")
    data = prepare(records, False, asof)
    out = []
    for name, series in sorted(data.items()):
        code, _, origin = json.loads(name)
        if code != "CPI_YOY" and any(v < 0 for vs in series.values() for _, v in vs):
            raise ValueError("Від’ємні доходи або видатки")
        item = dict(code=code, origin=origin, unit=TARGETS[code])
        try:
            item["forecast"] = predict(series, asof)
        except ValueError as exc:
            item["reason"] = str(exc)
        out.append(item)
    for code in sorted(set(TARGETS) - {r["code"] for r in out}):
        out.append(dict(code=code, reason="Немає незалежно підтверджених фактів"))
    return dict(asof=asof.isoformat(), series=out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path")
    parser.add_argument("asof", type=date.fromisoformat)
    args = parser.parse_args()
    with open(args.csv_path, newline="", encoding="utf-8-sig") as f:
        print(json.dumps(forecast(csv.DictReader(f, strict=True), args.asof),
                         ensure_ascii=False, indent=2, allow_nan=False))
