"""Дослідницький відбір за історичними зрізами. Склад моделі не змінюється."""

import calendar
import csv
import json
import math
import sys
from collections import defaultdict
from datetime import date
from statistics import mean, correlation, StatisticsError

from .catalog import load_catalog
from .validate import finite_number, valid_period


def period_info(p, quarterly):
    if not valid_period(p, quarterly=quarterly) or ("Q" in p) != quarterly:
        raise ValueError("Не змішуйте частоти")
    year = int(p[:4])
    month = int(p[-1])*3 if quarterly else int(p[-2:])
    return (year*12+month-1)//(3 if quarterly else 1), date(year, month, calendar.monthrange(year, month)[1])


def end(index, quarterly):
    year, part = divmod(index, 4 if quarterly else 12)
    month = (part+1)*(3 if quarterly else 1)
    return date(year, month, calendar.monthrange(year, month)[1])


def prepare(records, quarterly, asof):
    """Ключ ряду включає територію та походження. Відомі лише схвалені редакції."""
    if asof > date.today():
        raise ValueError("Майбутня дата зрізу")
    catalog = load_catalog()
    series = defaultdict(lambda: defaultdict(list))
    for r in records:
        if (r["status"] != "підтверджено" or r["independent"] != "так"
                or r["kind"] not in ("факт", "оцінка")):
            continue
        code = r["code"]
        idx, finish = period_info(r["period"], quarterly)
        published, received, reviewed = [date.fromisoformat(r[k]) for k in
                                         ("published_at", "retrieved_at", "verified_at")]
        if reviewed > asof:
            continue
        item = catalog[code]
        if (not finish <= published <= received <= reviewed or item["unit"] != r["unit"]
                or item["frequency"] == "Y" or (finish.year >= 2022 and
                item["frequency"] != ("Q" if quarterly else "M"))):
            raise ValueError("Невідповідність одиниці, частоти або дат")
        if any(not r[k].strip() for k in ("territory", "origin", "source", "methodology")):
            raise ValueError("Неповне походження")
        name = json.dumps([code, r["territory"], r["origin"]], ensure_ascii=False)
        versions = series[name][idx]
        if not finite_number(r["value"]):
            raise ValueError("Некоректний запис числа")
        value = float(r["value"])
        if not math.isfinite(value) or any(d == reviewed for d, _ in versions):
            raise ValueError("Неоднозначна редакція або хибне число")
        versions.append((reviewed, value))
        versions.sort()
    return series


def known(data, idx, cutoff):
    return next((v for d, v in reversed(data.get(idx, ())) if d <= cutoff), None)


def corr(pairs):
    try:
        return correlation(*zip(*pairs)) if len(pairs) >= 3 else None
    except StatisticsError:
        return None


def evaluate(x, y, lag, horizon, quarterly=False):
    """Розширюване навчання, перша відома оцінка цілі та останнє доступне значення як база."""
    limit = 2 if quarterly else 6
    if (type(lag) is not int or type(horizon) is not int
            or not 0 <= lag <= limit or not 1 <= horizon <= limit):
        raise ValueError("Недопустима затримка або горизонт")
    samples, errors = [], []
    for t, versions in sorted(y.items()):
        origin = t-horizon
        cutoff = end(origin, quarterly)
        feature = known(x, origin-lag, cutoff)
        if feature is None:
            continue
        release, actual = versions[0]
        train = [(a, b) for a, b, d in samples if d <= cutoff]
        samples.append((feature, actual, release))
        if len(train) < 24:
            continue
        prior = next((known(y, i, cutoff) for i in sorted(y, reverse=True)
                      if i <= origin and known(y, i, cutoff) is not None), None)
        if prior is None:
            continue
        mx, my = map(mean, zip(*train))
        variance = sum((a-mx)**2 for a, _ in train)
        if variance:
            slope = sum((a-mx)*(b-my) for a, b in train)/variance
            errors.append((abs(actual-(my+slope*(feature-mx))), abs(actual-prior)))
    pairs = [(a,b) for a,b,_ in samples]
    mid = len(pairs)//2
    left, right = corr(pairs[:mid]), corr(pairs[mid:])
    stable = (left is not None and right is not None and left*right > 0 and abs(left-right) <= .25)
    gain = None
    if len(errors) >= 12:
        model, base = map(mean, zip(*errors))
        if base:
            gain = 1-model/base
    return dict(lag=lag, horizon=horizon, pairs=len(pairs), correlation=corr(pairs),
                halves=[left, right], stable=stable, trials=len(errors), gain=gain)


def select(series, target, quarterly=False):
    if not series.get(target):
        raise ValueError("Немає перевіреного цільового ряду")
    results, active = {}, []
    limit = 2 if quarterly else 6
    for key in sorted(series):
        if key == target:
            continue
        x = series[key]
        scores = [evaluate(x, series[target], lag, h, quarterly)
                  for h in range(1, limit+1) for lag in range(limit+1)]
        usable = [s for s in scores if s["gain"] is not None]
        good = [s for s in usable if s["stable"] and s["gain"] > 0]
        group = "резервний"
        if good:
            group = "активний"
        elif len(usable) == len(scores) and all(s["gain"] <= 0 for s in usable):
            group = "архівний"
        best = max((s["gain"] for s in good), default=-math.inf)
        results[key] = dict(group=group, scores=scores, duplicates=[])
        if good:
            active.append((-best, key))
    kept = []
    for _, key in sorted(active):
        for other in kept:
            common = sorted(series[key].keys() & series[other].keys())
            r = corr([(series[key][i][0][1], series[other][i][0][1]) for i in common])
            if len(common) >= 36 and r is not None and abs(r) >= .995:
                results[key]["duplicates"].append(other)
                results[key]["group"] = "резервний"
        if results[key]["group"] == "активний":
            kept.append(key)
    return results


if __name__ == "__main__":
    path, code, territory, origin, frequency, day = sys.argv[1:]
    if frequency not in ("Q","M") or date.fromisoformat(day) > date.today():
        raise ValueError("Перевірте дату й частоту")
    with open(path, encoding="utf-8-sig") as stream:
        data = prepare(csv.DictReader(stream), frequency == "Q", date.fromisoformat(day))
    target = json.dumps([code, territory, origin], ensure_ascii=False)
    print(json.dumps(select(data, target, frequency == "Q"), ensure_ascii=False, allow_nan=False, indent=2))
