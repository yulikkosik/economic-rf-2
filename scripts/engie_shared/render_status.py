"""Deterministic Ukrainian status report from canonical four tables; no network."""
import csv
import hashlib
import json
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP

ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/"reports/block0051"
DEST=ROOT/"docs/chat-history/ENGIE-STATUS.md"
def count(n):return f"{n:,}".replace(","," ")
def pct(n,d):
    return str((Decimal(n)*100/Decimal(d)).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)).replace(".",",")+"%"
def read_csv(name):
    with (SRC/name).open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def main():
    names=["table1.csv","table2.csv","table3.csv","table4.csv","summary.json"]
    rows=read_csv("table1.csv")
    s=json.loads((SRC/"summary.json").read_text(encoding="utf-8"))
    expected=sum(int(r["expected"]) for r in rows)
    filled=sum(int(r["filled"]) for r in rows)
    confirmed=sum(int(r["confirmed"]) for r in rows)
    nonempty=sum(int(r["filled"])>0 for r in rows)
    assert len(rows)==s["catalog_indicators"]==38
    assert len({r["code"] for r in rows})==len(rows)
    assert (expected,filled,confirmed,nonempty)==(s["catalog_expected"],s["catalog_cells"],s["confirmed_cells"],s["catalog_nonempty"])
    periods=[k for k in rows[0] if k[:4].isdigit()]
    assert len(periods)==s["calendar_periods"]
    for r in rows:
        assert sum(bool(r[p].strip()) for p in periods)==int(r["filled"])
        assert 0<=int(r["confirmed"])<=int(r["filled"])<=int(r["expected"])
    t2,t3,t4=[read_csv(n) for n in names[1:4]]
    labels={"no_admitted_observation":"Немає допущених даних","research_estimate_not_independently_confirmed":"Дослідницька оцінка; незалежність не підтверджено","research_estimate_brazil_partner_fob":"Дзеркальна оцінка FOB за митницею Бразилії; не національний експорт РФ","research_estimate_reviewed_additive":"Дослідницька оцінка з рецензованого пакета; не суворо незалежне підтвердження","verified_eu_legal_first_listings":"Підтверджено за додатком I до Регламенту ЄС № 269/2014 (нові включення)"}
    l=["# Енжі — єдиний стан проєкту","", "Джерело: канонічні таблиці проєкту «Економіка РФ 2.0». Цей звіт відтворюється автоматично; перед використанням звірити хеші файлів.","",
       "## Таблиця №1 — фактичні дані та дослідницькі оцінки","",
       f"- Наповнення: **{count(filled)} / {count(expected)} ({pct(filled,expected)})**.",
       f"- Незалежно підтверджено: **{count(confirmed)} / {count(expected)} ({pct(confirmed,expected)})**.",
       f"- Пропуски: **{count(expected-filled)}**.",
       f"- Показники з даними: **{nonempty} / {len(rows)}**.",
       f"- Повністю порожні показники: **{len(rows)-nonempty}**.",
       "", "| Код | Показник | Географія | Одиниця | Частота | Заповнено / очікується | Покриття | Незалежно підтверджено | Статус |","|---|---|---|---|---|---:|---:|---:|---|"]
    for r in rows:
        f,e,c=[int(r[k]) for k in ("filled","expected","confirmed")]
        l.append("| "+" | ".join([r["code"],r["indicator"],r["geography"],r["unit"],r["frequency"],f"{count(f)} / {count(e)}",pct(f,e),count(c),labels.get(r["status"],r["status"])])+" |")
    l += ["","Частоти: M — місячна (1991–2021 подано квартальні агрегати), Q — квартальна, Y — річна. Пропуск не дорівнює нулю.","",
        "## Таблиця №2 — прогнози","",
        f"- Основні показники з прогнозом: **{s['core_forecast_series']} / {len(rows)}**.",
        f"- Ряди з прогнозом разом із допоміжними: **{s['forecast_series']}**.",
        f"- Комбінації ряду, моделі та горизонту: **{s['forecast_model_horizon_pairs']}**.",
        "", "## Таблиця №3 — факт проти прогнозу","",
        f"- Контрольні прогнозні записи (ретроспективні): **{count(s['holdout_prediction_rows'])}**.",
        "", "## Таблиця №4 — похибки","",
        f"- Кандидатні моделі: **{count(s['model_candidate_rows'])}**.",
        "- Похибки й статуси дивитися у канонічній таблиці №4.",
        "", "## Обмеження","",
        f"- Допоміжні ряди в комплекті block0051: {s['auxiliary_series']}, клітинок {count(s['auxiliary_cells'])}. Інші дослідницькі масиви сюди не зараховано.",
        "- Незалежність непідтверджених клітинок ще не доведена; справжнє історичне прогнозування в реальному часі не підтверджене." if not s["strict_real_time_forecast"] and s["source_independence_not_reconfirmed"] else "- Статус незалежності та історичного прогнозування звірити з summary.json.",
        "- Не підміняти національні показники допоміжними даними, прогнозами чи неперевіреними кандидатами.",
        "", "## Канонічні файли та контроль версії","",
        "| Файл | SHA-256 |","|---|---|"]
    for n in names:
        h=hashlib.sha256((SRC/n).read_bytes()).hexdigest()
        l.append(f"| [{n}](../../reports/block0051/{n}) | `{h}` |")
    l+=["","Для повних значень, дат, моделей і похибок відкрити відповідні CSV. Не домислювати порожні значення.",""]
    DEST.write_text("\n".join(l),encoding="utf-8")
    print(f"Verified {len(rows)} indicators, {filled}/{expected}, {confirmed} independently confirmed; {len(t2)}/{len(t3)}/{len(t4)} rows in tables 2/3/4")
if __name__=="__main__":main()
