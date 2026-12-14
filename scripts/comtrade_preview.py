"""UN Comtrade: перевірка та збереження первинної відповіді (лише Python stdlib)."""
import argparse
import datetime as dt
import hashlib
import json
import math
import uuid
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = "https://comtradeapi.un.org/public/v1/preview/C/M/HS"

def build_url(period, reporter="276", partner="643", commodity="TOTAL", flow="M"):
    if len(period) != 6 or not period.isdigit() or not 1 <= int(period[4:]) <= 12:
        raise ValueError("period має формат YYYYMM")
    if not reporter.isdigit() or not partner.isdigit():
        raise ValueError("Коди країн мають бути числовими")
    if flow not in ("M", "X"):
        raise ValueError("flow має бути M або X")
    return BASE + "?" + urlencode(dict(period=period, reporterCode=reporter,
        partnerCode=partner, cmdCode=commodity, flowCode=flow))

def validate(payload, period, reporter, partner, flow, commodity):
    if isinstance(payload, dict) and payload.get("error"):
        raise ValueError("Помилка API: " + str(payload["error"]))
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("Очікується JSON із data[]")
    rows = payload["data"]
    if not rows:
        raise ValueError("Порожня вибірка НЕ означає нульову торгівлю")
    seen = set()
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"Рядок {i} не об'єкт")
        for key, expected in dict(period=period, reporterCode=reporter,
                partnerCode=partner, flowCode=flow, cmdCode=commodity).items():
            if key not in row or str(row[key]) != expected:
                raise ValueError(f"Рядок {i}: невідповідність {key}")
        value = row.get("primaryValue")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"Рядок {i}: немає числового primaryValue")
        if value < 0 or (isinstance(value, float) and not math.isfinite(value)):
            raise ValueError(f"Рядок {i}: primaryValue має бути скінченним і невід’ємним")
        signature = json.dumps(row, sort_keys=True, separators=(",", ":"))
        if signature in seen:
            raise ValueError(f"Рядок {i}: повний дублікат")
        seen.add(signature)
    return len(rows)

def save_snapshot(raw, output_dir, url, count):
    folder = Path(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(raw).hexdigest()
    target = folder / (digest + ".json")
    if target.exists() and target.read_bytes() != raw:
        raise RuntimeError("Конфлікт контрольної суми")
    if not target.exists():
        target.write_bytes(raw)
    passport = dict(request_url=url, retrieved_at_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
        raw_sha256=digest, records=count, raw_filename=target.name,
        status="preview_only_not_independently_verified",
        warning="Дата отримання не дорівнює даті первинної публікації")
    path = folder / (digest + ".passport.json")
    while True:
        try:
            stream = path.open("x", encoding="utf-8")
            break
        except FileExistsError:
            path = folder / f"{digest}.{uuid.uuid4().hex}.passport.json"
    with stream:
        json.dump(passport, stream, ensure_ascii=False, indent=2)
    return target

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--period", required=True)
    parser.add_argument("--reporter", default="276")
    parser.add_argument("--partner", default="643")
    parser.add_argument("--commodity", default="TOTAL")
    parser.add_argument("--flow", choices=("M", "X"), default="M")
    parser.add_argument("--output", default="data/raw/comtrade")
    args = parser.parse_args()
    url = build_url(args.period, args.reporter, args.partner, args.commodity, args.flow)
    with urlopen(Request(url, headers={"User-Agent": "economic-rf-research/1.0"}), timeout=30) as response:
        raw = response.read(5_000_001)
    if len(raw) > 5_000_000:
        raise ValueError("Відповідь більша за 5 МБ")
    count = validate(json.loads(raw), args.period, args.reporter, args.partner, args.flow, args.commodity)
    print(f"Збережено {count} записів: {save_snapshot(raw, args.output, url, count)}")

if __name__ == "__main__":
    main()
