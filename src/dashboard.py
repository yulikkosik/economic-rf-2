"""Статична аналітична панель без зовнішніх залежностей та мережевих запитів."""
import csv
import html
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INPUTS = (
    ("Газові маршрути", ROOT / "reports/route_months.csv", "series", "period", "value", "unit"),
    ("Дзеркальна торгівля", ROOT / "reports/mirror_months.csv", "series", "period", "value", "unit"),
)
PALETTE = ("#2563eb", "#d97706", "#059669", "#9333ea", "#dc2626", "#0891b2")


def read_series(path, group, period, value, unit):
    """Читає тільки числові записи з явними статусами та одиницями."""
    data = defaultdict(list)
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = (row[group] + (" · " + row["reporter"] if row.get("reporter") else ""), row[unit])
            month = row[period]
            if len(month) != 7 or month[4] != "-" or not month[:4].isdigit() or not month[5:].isdigit() or not 1 <= int(month[5:]) <= 12:
                raise ValueError(f"Невірний місяць: {month}")
            identity = (key, month)
            if identity in seen:
                raise ValueError(f"Повторний запис місяця для {key[0]}: {month}")
            seen.add(identity)
            number = float(row[value])
            if not math.isfinite(number):
                raise ValueError("Нескінченне значення")
            data[key].append((month, number, row.get("status", "потребує перевірки")))
    for items in data.values():
        items.sort(key=lambda item: item[0])
    return data


def quality_summary(path):
    """Підрахунок покриття та статусів без оцінювання правдивості джерела."""
    groups = defaultdict(lambda: {"months": set(), "rows": 0, "statuses": defaultdict(int), "confidence": defaultdict(int)})
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            name = row["series"] + (" · " + row["reporter"] if row.get("reporter") else "")
            key = (name, row["unit"])
            month = row["period"]
            if len(month) != 7 or month[4] != "-" or not month[:4].isdigit() or not month[5:].isdigit() or not 1 <= int(month[5:]) <= 12:
                raise ValueError(f"Невірний місяць: {month}")
            entry = groups[key]
            month_id = int(month[:4]) * 12 + int(month[5:])
            if month_id in entry["months"]:
                raise ValueError(f"Повторний запис місяця для {key[0]}: {month}")
            entry["rows"] += 1
            entry["months"].add(int(month[:4]) * 12 + int(month[5:]))
            entry["statuses"][row.get("status", "").strip() or "не вказано"] += 1
            entry["confidence"][row.get("confidence", "").strip() or "не вказано"] += 1
    return groups


def quality_html(entry):
    months = entry["months"]
    span = max(months) - min(months) + 1
    coverage = 100 * len(months) / span
    statuses = ", ".join(f"{html.escape(k)}: {v}" for k, v in sorted(entry["statuses"].items()))
    confidence = ", ".join(f"{html.escape(k)}: {v}" for k, v in sorted(entry["confidence"].items()))
    return (f'<p>Повнота між першою та останньою датою: {len(months)}/{span} місяців '
            f'({coverage:.1f}%). Статуси: {statuses}. '
            f'Заявлена впевненість джерела: {confidence}. '
            'Повнота не означає достовірності; оцінки джерел не є незалежною перевіркою.</p>')


def chart(title, key, items, color):
    """SVG із незалежною шкалою для кожного показника."""
    values = [v for _, v, _ in items]
    top = max(values) if values else 1
    top = max(top, 1)
    width, height = 760, 235
    def month_number(period):
        return int(period[:4]) * 12 + int(period[5:]) - 1

    start, end = month_number(items[0][0]), month_number(items[-1][0])
    segments, segment = [], []
    for month, value, _ in items:
        x = 48 + (month_number(month) - start) * 682 / max(end - start, 1)
        y = 195 - value / top * 160
        if segment and month_number(month) != previous + 1:
            segments.append(segment)
            segment = []
        segment.append(f"{x:.1f},{y:.1f}")
        previous = month_number(month)
    if segment:
        segments.append(segment)
    missing = end - start + 1 - len(set(month_number(month) for month, _, _ in items))
    paths = "".join(
        f'<polyline fill="none" stroke="{color}" stroke-width="3" points="{" ".join(points)}"/>'
        for points in segments
    )
    grid = "".join(f'<line class="gridline" x1="48" y1="{195 - i * 40}" x2="730" y2="{195 - i * 40}"/>' for i in range(5))
    grid += "".join(f'<line class="gridline" x1="{48 + i * 682 / 12:.1f}" y1="35" x2="{48 + i * 682 / 12:.1f}" y2="195"/>' for i in range(13))
    heading = html.escape(title + " · " + key[0] + " (" + key[1] + ")")
    first, last = items[0][0], items[-1][0]
    return (f'<section class="panel"><h2>{heading}</h2>'
            f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{heading}">'
            f'<line x1="48" y1="35" x2="48" y2="195" stroke="#94a3b8"/>'
            f'<line x1="48" y1="195" x2="730" y2="195" stroke="#94a3b8"/>'
            f'{grid}{paths}'
            f'<text x="48" y="220" font-size="13">{html.escape(first)}</text>'
            f'<text x="660" y="220" font-size="13">{html.escape(last)}</text>'
            f'<text x="50" y="27" font-size="13">Максимум: {top:,.2f}</text></svg>'
            f'<p>Записів: {len(items)}. Пропущених місяців між першою та останньою датою: {missing}. Статус: потребує незалежної перевірки.</p></section>')


def build(output):
    panels = []
    for title, path, group, period, value, unit in INPUTS:
        quality = quality_summary(path)
        for index, (key, items) in enumerate(sorted(read_series(path, group, period, value, unit).items())):
            rendered = chart(title, key, items, PALETTE[index % len(PALETTE)])
            panels.append(rendered.replace("</section>", quality_html(quality[key]) + "</section>"))
    page = ('<!doctype html><html lang="uk"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>Економіка РФ 2.0 — аналітична панель</title>'
            '<style>body{font-family:system-ui;background:#f3f6fb;color:#14243a;margin:0;padding:20px}'
            'main{max-width:1100px;margin:auto}.panel{background:white;border-radius:12px;'
            'padding:18px;margin:18px 0;box-shadow:0 2px 8px #0001}svg{width:100%;height:auto}'
            '.gridline{stroke:#b8b8b8;stroke-opacity:.45;stroke-width:.8}'
            '@media(max-width:600px){body{padding:10px}.panel{padding:10px;margin:12px 0}}'
            'h1{font-size:1.7rem}h2{font-size:1.1rem}p{line-height:1.5}</style>'
            '<main><h1>Економіка РФ 2.0</h1><p>Етап 4: попередня панель. '
            'Показано лише наявні газові маршрути та двосторонню торгівлю. '
            'Це не сукупні показники економіки РФ. Значення не підтверджені незалежно. '
            'Офіційні російські ціни навмисно не включено.</p>'
            + "".join(panels) + '</main></html>')
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(page, encoding="utf-8")
    return len(panels)


if __name__ == "__main__":
    count = build(ROOT / "charts" / "dashboard.html")
    print(f"Побудовано {count} графіків: charts/dashboard.html")
