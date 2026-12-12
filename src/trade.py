"""Перевірка країн, напрямку поставки та членства в ЄАЕС."""

from datetime import date

# Дволітерні коди ISO 3166-1 з довідника iso-codes.
COUNTRIES = frozenset("""
AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ
BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM
DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS
GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN
KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ
MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM
PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV
SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI
VN VU WF WS YE YT ZA ZM ZW
""".split())

ACCESSION = {
    "BY": date(2015, 1, 1),
    "KZ": date(2015, 1, 1),
    "RU": date(2015, 1, 1),
    "AM": date(2015, 1, 2),
    "KG": date(2015, 8, 12),
}
POST_SOVIET = frozenset("AM AZ BY EE GE KG KZ LT LV MD TJ TM UA UZ".split())


def operation_date(value):
    if not isinstance(value, str):
        raise ValueError("Укажіть дату операції")
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise ValueError("Некоректна дата операції") from None
    if value != day.isoformat() or day.year < 1991:
        raise ValueError("Потрібна дата РРРР-ММ-ДД від 1991 року")
    return day


def partner_group(country, *, transaction_date):
    """Визначає одну групу партнера на день операції."""
    if country not in COUNTRIES or country == "RU":
        raise ValueError("Потрібен код іноземного партнера")
    day = operation_date(transaction_date)
    if country in ACCESSION and day >= ACCESSION[country]:
        return "ЄАЕС"
    if country in POST_SOVIET:
        return "Інші пострадянські країни"
    return "Далеке зарубіжжя"


def route(entry):
    """Перевіряє простий маршрут між різними державами без циклів."""
    via = [] if entry["transit"] == "без транзиту" else entry["transit"].split(">")
    path = [entry["dispatch"], *via, entry["destination"]]
    if any(country not in COUNTRIES for country in [entry["origin"], *path]):
        raise ValueError("Невідомий код країни")
    if len(set(path)) != len(path):
        raise ValueError("Маршрут повторює країну або кінцеву точку")
    return path


def check_shipment(entry, code, partner, period):
    """Перевіряє зв’язок контрагента з поставкою, повертає її групу."""
    value = entry.get("transaction_date")
    day = operation_date(value)
    if period not in {value[:4], value[:7], f"{day.year}-Q{(day.month - 1) // 3 + 1}"}:
        raise ValueError("Дата поставки поза звітним періодом")
    path = route(entry)
    if code == "EXPORT":
        if path[0] != "RU":
            raise ValueError("Експорт РФ має починатися в РФ")
        related = {path[-1]}
    else:
        if path[-1] != "RU":
            raise ValueError("Поставка до РФ має завершуватися в РФ")
        related = {entry["origin"], path[0]} if code == "IMPORT" else set(path[:-1])
    if entry["origin"] == path[-1] and not documented(entry, "return_document"):
        raise ValueError("Повернення до країни походження потребує документа")
    if partner not in related and not documented(entry, "partner_document"):
        raise ValueError("Для окремого контрагента потрібне підтвердження договору")
    return partner_group(partner, transaction_date=value)


def documented(entry, field):
    return isinstance(entry.get(field), str) and bool(entry[field].strip())


def evidence_status(db, entry, source, code, review=None):
    """Відрізняє відсутні реквізити, посилання та зафіксований висновок."""
    if not documented(entry, "document"):
        if review is not None:
            raise ValueError("Немає документа для перевірки")
        return "без посилання"
    if review is None:
        return "лише посилання"
    fields = ("document", "reviewer", "reference", "checked_at", "conclusion")
    if not isinstance(review, dict) or not all(documented(review, k) for k in fields):
        raise ValueError("Неповний висновок перевірки")
    reviewer = review["reviewer"]
    if reviewer.strip().casefold() == source.strip().casefold() or not db.execute(
        "SELECT 1 FROM sources WHERE source=?", (reviewer,)
    ).fetchone():
        raise ValueError("Потрібне інше зареєстроване джерело перевірки")
    if (review["document"] != entry["document"]
            or review["reference"].strip() == entry["document"].strip()
            or review.get("authentic") is not True or review["conclusion"] != code):
        raise ValueError("Висновок не підтверджує цей документ і вид операції")
    checked = operation_date(review["checked_at"])
    if not operation_date(entry["transaction_date"]) <= checked <= date.today():
        raise ValueError("Некоректна дата перевірки")
    if code == "VIOLATION":
        if (review.get("final") is not True
                or not all(documented(review, k) for k in ("authority", "case", "decision_date"))
                or not operation_date(entry["transaction_date"]) <= operation_date(review["decision_date"]) <= checked):
            raise ValueError("Потрібне остаточне рішення компетентного органу")
    return "незалежна перевірка зафіксована"
