"""Reviewed, fail-closed admissions for reports/block0051/table1.csv."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterator


TABLE = Path("reports/block0051/table1.csv")
SUMMARY = Path("reports/block0051/summary.json")
GAPS = Path("reports/block0051/gaps.csv")
LINEAGE = Path("reports/block0051/lineage.csv")
JOURNAL = Path("reports/block0051/admission_journal.jsonl")
CATALOG = Path("data/catalog.csv")
PERIOD_COLUMNS_START = 10
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
BOT_MARKERS = (b"captcha", b"cloudflare", b"access denied", b"verify you are human")
QUARTER_END_MONTHS = {"03", "06", "09", "12"}


class AdmissionError(ValueError):
    """A candidate is unsafe, incomplete, conflicting, or inconsistent."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _log(root: Path, attempt_id: str, event: str, **details: Any) -> None:
    path = root / JOURNAL
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"at": _utc_now(), "attempt_id": attempt_id, "event": event, **details}
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def record_blocked_candidate(root: Path, attempt_id: str, code: str, period: str,
                            reason: str) -> None:
    """Persist an explicit blocked outcome when the evidence threshold is not met."""
    root = root.resolve()
    _ensure_not_main(root)
    _log(root, attempt_id, "admission_blocked", code=code, period=period, reason=reason)


def _git(root: Path, *args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(root), *args], text=True, stderr=subprocess.PIPE
        ).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise AdmissionError(f"Git перевірка не вдалася: {exc}") from exc


def _check_head(root: Path, expected_head: str) -> str:
    if not GIT_SHA_RE.fullmatch(expected_head):
        raise AdmissionError("Очікуваний SHA головного коміту має бути повним SHA-1.")
    branch = _git(root, "branch", "--show-current")
    if branch == "main":
        raise AdmissionError("Запис у main заборонений; працюйте у гілці для PR.")
    actual = _git(root, "rev-parse", "HEAD")
    if actual != expected_head:
        raise AdmissionError(
            f"Конфлікт Git: очікувався {expected_head}, поточний HEAD {actual}."
        )
    return actual


def _ensure_not_main(root: Path) -> None:
    if _git(root, "branch", "--show-current") == "main":
        raise AdmissionError("Зміни main заборонені; працюйте у гілці для PR.")


@contextmanager
def _lock(root: Path) -> Iterator[None]:
    import fcntl

    lock_path = Path(_git(root, "rev-parse", "--git-path", "admission-system.lock"))
    if not lock_path.is_absolute():
        lock_path = root / lock_path
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _read_csv(path: Path, delimiter: str = ",") -> tuple[list[str], list[dict[str, str]]]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter=delimiter)
            if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
                raise AdmissionError(f"Пошкоджений заголовок CSV: {path}.")
            rows = []
            for line_number, row in enumerate(reader, 2):
                if None in row or any(value is None for value in row.values()):
                    raise AdmissionError(f"Пошкоджений рядок {line_number}: {path}.")
                rows.append(dict(row))
            return list(reader.fieldnames), rows
    except (OSError, UnicodeError, csv.Error) as exc:
        raise AdmissionError(f"Не вдалося прочитати {path}: {exc}") from exc


def _write_csv(header: list[str], rows: list[dict[str, str]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=header, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise AdmissionError(f"Пошкоджений JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise AdmissionError(f"Очікувався JSON-об'єкт у {path}.")
    return value


def _period_columns(header: list[str]) -> list[str]:
    return header[PERIOD_COLUMNS_START:]


def _eligible_periods(frequency: str, periods: list[str]) -> list[str]:
    if frequency == "M":
        return [p for p in periods if re.fullmatch(r"\d{4}-Q[1-4]|\d{4}-\d{2}", p)]
    if frequency == "Q":
        return [p for p in periods if (
            re.fullmatch(r"\d{4}-Q[1-4]", p)
            or (re.fullmatch(r"\d{4}-\d{2}", p) and p[-2:] in QUARTER_END_MONTHS)
        )]
    if frequency == "Y":
        return [p for p in periods if re.fullmatch(r"\d{4}", p)]
    raise AdmissionError(f"Непідтримувана частота показника: {frequency}.")


def discover_gaps(root: Path) -> list[dict[str, str]]:
    """Return all blank indicator-period cells, without treating them as zero."""
    root = root.resolve()
    _ensure_not_main(root)
    try:
        header, rows = _read_csv(root / TABLE)
        periods = _period_columns(header)
        gaps = []
        unsupported_annual = []
        for row in rows:
            eligible = _eligible_periods(row["frequency"], periods)
            if row["frequency"] in ("M", "Q") and len(eligible) != int(row["expected"]):
                raise AdmissionError(f"Календар не відповідає частоті у {row['code']}.")
            if row["frequency"] == "Y" and not eligible:
                unsupported_annual.append(row["code"])
            gaps.extend({"code": row["code"], "period": period} for period in eligible
                        if not row[period])
        _log(root, "gap-scan", "gaps_discovered", count=len(gaps),
             unsupported_annual=unsupported_annual)
        return gaps
    except Exception as exc:
        _log(root, "gap-scan", "gap_scan_rejected", reason=str(exc))
        raise


def fetch_and_archive(root: Path, url: str, archive_path: str) -> dict[str, str]:
    """Fetch an HTTPS source, reject common anti-bot responses, and archive exact bytes."""
    root = root.resolve()
    attempt_id = f"fetch-{_digest(url.encode())[:16]}"
    _ensure_not_main(root)
    _log(root, attempt_id, "source_fetch_started", url=url, archive_path=archive_path)
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise AdmissionError("Першоджерело має бути доступним за HTTPS URL.")
        if parsed.hostname.endswith(".ru") or parsed.hostname == "ru":
            raise AdmissionError("Офіційні джерела РФ заборонені.")
        target = (root / archive_path).resolve()
        if not target.is_relative_to(root):
            raise AdmissionError("Шлях архіву виходить за межі репозиторію.")
        request = urllib.request.Request(
            url, headers={"User-Agent": "economic-rf-admission/1.0"}
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = response.read()
                content_type = response.headers.get("Content-Type", "").lower()
        except (OSError, urllib.error.URLError) as exc:
            raise AdmissionError(f"Не вдалося отримати першоджерело {url}: {exc}") from exc
        if not payload:
            raise AdmissionError(f"Порожня відповідь першоджерела: {url}.")
        body_start = payload.lstrip()[:256].lower()
        is_html = "html" in content_type or b"<html" in body_start or b"<!doctype html" in body_start
        if is_html and any(marker in payload.lower() for marker in BOT_MARKERS):
            raise AdmissionError(f"Замість першоджерела отримано антибот-сторінку: {url}.")
        if target.exists() and target.read_bytes() != payload:
            raise AdmissionError(f"Відмова перезаписати наявний архів: {archive_path}.")
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(payload)
        result = {
            "url": url,
            "archive_path": target.relative_to(root).as_posix(),
            "retrieved_at": _utc_now(),
            "sha256": _digest(payload),
        }
        _log(root, attempt_id, "source_archived", archive_path=result["archive_path"],
             sha256=result["sha256"])
        return result
    except Exception as exc:
        _log(root, attempt_id, "source_fetch_rejected", reason=str(exc))
        raise


def _verify_candidate(root: Path, candidate: dict[str, Any], table_row: dict[str, str],
                      catalog_row: dict[str, str]) -> None:
    required = (
        "id", "code", "period", "value", "unit", "geography", "frequency",
        "definition", "method", "status", "review_status", "reviewer", "reviewed_at",
        "source_independence_checked", "definition_match_checked", "period_complete",
        "sources",
    )
    missing = [key for key in required if key not in candidate]
    if missing:
        raise AdmissionError(f"У паспорті бракує полів: {', '.join(missing)}.")
    if not isinstance(candidate["id"], str) or not ID_RE.fullmatch(candidate["id"]):
        raise AdmissionError("Некоректний ідентифікатор паспорта.")
    if candidate["code"] != table_row["code"]:
        raise AdmissionError("Код показника не збігається з рядком таблиці.")
    if candidate["period"] not in table_row:
        raise AdmissionError("Період відсутній у календарі таблиці №1.")
    eligible = _eligible_periods(table_row["frequency"], list(table_row))
    if candidate["period"] not in eligible:
        raise AdmissionError("Період не відповідає частоті показника.")
    if not candidate["period"] or table_row[candidate["period"]]:
        raise AdmissionError("Клітинка вже заповнена або період порожній.")
    for field in ("unit", "geography", "frequency"):
        expected = table_row[field]
        if candidate[field] != expected or catalog_row.get(field) != expected:
            raise AdmissionError(f"Невідповідність виміру {field}: очікувалося {expected}.")
    if candidate["definition"] != catalog_row.get("meaning"):
        raise AdmissionError("Визначення не збігається з каталогом показників.")
    if candidate["review_status"] != "approved_research_only":
        raise AdmissionError("Потрібен явний рецензований допуск approved_research_only.")
    if not all(isinstance(candidate[key], str) and candidate[key].strip()
               for key in ("reviewer", "reviewed_at", "method", "status")):
        raise AdmissionError("Рецензент, дата, метод і статус мають бути вказані.")
    for flag in ("source_independence_checked", "definition_match_checked", "period_complete"):
        if candidate[flag] is not True:
            raise AdmissionError(f"Не підтверджено обов'язкову перевірку {flag}.")
    try:
        number = Decimal(str(candidate["value"]))
    except InvalidOperation as exc:
        raise AdmissionError("Значення не є десятковим числом.") from exc
    if not number.is_finite() or number < 0:
        raise AdmissionError("Значення має бути скінченним невід'ємним числом.")
    if number == 0 and not (
        candidate.get("zero_basis") and candidate.get("complete_month_reviewed") is True
    ):
        raise AdmissionError("Нуль без доказу повноти періоду заборонений.")
    sources = candidate["sources"]
    if not isinstance(sources, list) or len(sources) < 2:
        raise AdmissionError("Потрібно щонайменше два незалежні першоджерела.")
    independent_groups: set[str] = set()
    publishers: set[str] = set()
    source_values: list[Decimal] = []
    source_roles: set[str] = set()
    for source in sources:
        if not isinstance(source, dict):
            raise AdmissionError("Некоректний опис джерела.")
        for key in ("url", "archive_path", "sha256", "independent_group", "primary",
                    "covers_period", "period", "value", "unit", "geography",
                    "definition", "role"):
            if key not in source:
                raise AdmissionError(f"У джерелі бракує поля {key}.")
        parsed = urllib.parse.urlparse(source["url"])
        if parsed.scheme != "https" or not parsed.hostname or parsed.hostname.endswith(".ru"):
            raise AdmissionError("Дозволені лише HTTPS першоджерела поза доменами РФ.")
        if source["period"] != candidate["period"]:
            raise AdmissionError("Період у джерелі не збігається з клітинкою.")
        for field in ("unit", "geography", "definition"):
            if source[field] != candidate[field]:
                raise AdmissionError(f"Джерело не підтверджує вимір {field}.")
        if source["primary"] is not True or source["covers_period"] is not True:
            raise AdmissionError("Джерело не є повним первинним джерелом для періоду.")
        if source["role"] not in ("replication", "component"):
            raise AdmissionError("Роль джерела має бути replication або component.")
        source_roles.add(source["role"])
        try:
            source_value = Decimal(str(source["value"]))
        except InvalidOperation as exc:
            raise AdmissionError("Значення першоджерела не є числом.") from exc
        if not source_value.is_finite() or source_value < 0:
            raise AdmissionError("Значення першоджерела має бути скінченним і невід'ємним.")
        source_values.append(source_value)
        publishers.add(parsed.hostname.lower())
        group = source["independent_group"]
        if not isinstance(group, str) or not group.strip():
            raise AdmissionError("Для джерела потрібна група незалежності.")
        independent_groups.add(group)
        if not SHA256_RE.fullmatch(str(source["sha256"])):
            raise AdmissionError("Некоректний SHA-256 першоджерела.")
        archive = (root / str(source["archive_path"])).resolve()
        if not archive.is_relative_to(root.resolve()) or not archive.is_file():
            raise AdmissionError("Архів першоджерела відсутній або поза репозиторієм.")
        if _digest(archive.read_bytes()) != source["sha256"]:
            raise AdmissionError(f"SHA-256 архіву не збігається: {source['archive_path']}.")
    if len(independent_groups) < 2:
        raise AdmissionError("Джерела походять з однієї групи, незалежність не доведена.")
    if len(publishers) < 2:
        raise AdmissionError("Першоджерела мають походити з різних видавців.")
    expected_value = Decimal(str(candidate["value"]))
    if source_roles == {"replication"} and any(value != expected_value for value in source_values):
        raise AdmissionError("Незалежні першоджерела суперечать допущеному значенню.")
    if source_roles == {"component"}:
        if sum(source_values, Decimal(0)) != expected_value:
            raise AdmissionError("Сума компонентів першоджерел не збігається зі значенням.")
        if not candidate.get("aggregation"):
            raise AdmissionError("Для компонентів першоджерел потрібен опис агрегації.")
    if len(source_roles) != 1:
        raise AdmissionError("Не можна змішувати повні значення та компоненти джерел.")


def _csv_row(header: list[str], values: dict[str, str]) -> dict[str, str]:
    if set(header) != set(values):
        raise AdmissionError("Схема CSV не відповідає очікуваній; файл може бути пошкоджений.")
    return values


def _stage_and_replace(root: Path, expected_head: str, files: dict[Path, bytes],
                       before: dict[Path, str]) -> None:
    _check_head(root, expected_head)
    staged: dict[Path, Path] = {}
    replaced: list[Path] = []
    originals = {path: (root / path).read_bytes() if (root / path).exists() else None
                 for path in files}
    try:
        for path, content in files.items():
            target = root / path
            current = target.read_bytes() if target.exists() else b""
            if _digest(current) != before[path]:
                raise AdmissionError(f"Конфлікт файлу перед записом: {path}.")
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix=f".{target.name}.",
                                             delete=False) as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
                staged[path] = Path(stream.name)
        _check_head(root, expected_head)
        for path in files:
            target = root / path
            current = target.read_bytes() if target.exists() else b""
            if _digest(current) != before[path]:
                raise AdmissionError(f"Конфлікт файлу перед заміною: {path}.")
        for path, temp_path in staged.items():
            os.replace(temp_path, root / path)
            replaced.append(path)
    except Exception:
        for path in reversed(replaced):
            target = root / path
            if originals[path] is None:
                target.unlink(missing_ok=True)
                continue
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix=f".{target.name}.rollback.",
                                             delete=False) as stream:
                stream.write(originals[path])
                stream.flush()
                os.fsync(stream.fileno())
                rollback = Path(stream.name)
            os.replace(rollback, target)
        raise
    finally:
        for temp_path in staged.values():
            temp_path.unlink(missing_ok=True)


def admit(root: Path, candidate: dict[str, Any], expected_head: str) -> dict[str, Any]:
    """Validate a reviewed passport and commit its one-cell delta, or make no data changes."""
    root = root.resolve()
    if not isinstance(candidate, dict):
        raise AdmissionError("Паспорт має бути JSON-об'єктом.")
    attempt_id = str(candidate.get("id", "unknown"))
    _ensure_not_main(root)
    _log(root, attempt_id, "admission_started", expected_head=expected_head)
    try:
        if not ID_RE.fullmatch(attempt_id):
            raise AdmissionError("Некоректний ідентифікатор паспорта.")
        with _lock(root):
            _check_head(root, expected_head)
            table_bytes = (root / TABLE).read_bytes()
            summary_bytes = (root / SUMMARY).read_bytes()
            gaps_bytes = (root / GAPS).read_bytes()
            lineage_bytes = (root / LINEAGE).read_bytes()
            before = {
                TABLE: _digest(table_bytes),
                SUMMARY: _digest(summary_bytes),
                GAPS: _digest(gaps_bytes),
                LINEAGE: _digest(lineage_bytes),
            }
            table_header, table_rows = _read_csv(root / TABLE)
            summary = _load_json(root / SUMMARY)
            gaps_header, gap_rows = _read_csv(root / GAPS)
            lineage_header, lineage_rows = _read_csv(root / LINEAGE)
            if not table_rows or len({r["code"] for r in table_rows}) != len(table_rows):
                raise AdmissionError("Таблиця №1 порожня або містить дубль показника.")
            period_columns = _period_columns(table_header)
            cell_count = sum(bool(row[period]) for row in table_rows for period in period_columns)
            expected_count = sum(int(row["expected"]) for row in table_rows)
            nonempty_count = sum(
                any(row[period] for period in period_columns) for row in table_rows
            )
            confirmed_count = sum(int(row["confirmed"]) for row in table_rows)
            if (int(summary.get("catalog_cells", -1)) != cell_count
                    or int(summary.get("catalog_expected", -1)) != expected_count
                    or int(summary.get("catalog_nonempty", -1)) != nonempty_count
                    or int(summary.get("confirmed_cells", -1)) != confirmed_count):
                raise AdmissionError("Зіпсоване зведення: лічильники не відповідають таблиці.")
            for row in table_rows:
                eligible_periods = _eligible_periods(row["frequency"], period_columns)
                if row["frequency"] in ("M", "Q") and len(eligible_periods) != int(row["expected"]):
                    raise AdmissionError(f"Календар не відповідає частоті у {row['code']}.")
                if any(row[period] for period in period_columns
                       if period not in eligible_periods):
                    raise AdmissionError(f"Є значення поза частотою показника {row['code']}.")
                count = sum(bool(row[period]) for period in period_columns)
                if int(row["filled"]) != count:
                    raise AdmissionError(f"Зіпсований лічильник у рядку {row['code']}.")
                expected_pct = (Decimal(count) * 100 / Decimal(row["expected"])).quantize(
                    Decimal("0.000001"), rounding=ROUND_HALF_UP
                )
                if Decimal(row["filled_pct"]) != expected_pct:
                    raise AdmissionError(f"Зіпсований відсоток заповнення у {row['code']}.")
            code_matches = [row for row in table_rows if row["code"] == candidate.get("code")]
            if len(code_matches) != 1:
                raise AdmissionError("Показник відсутній або задубльований у таблиці.")
            table_row = code_matches[0]
            period = candidate.get("period")
            if not isinstance(period, str) or period not in table_row:
                raise AdmissionError("Період відсутній у календарі таблиці №1.")
            passport_path = Path("reports/block0051/passports") / f"{attempt_id}.json"
            existing_passport = root / passport_path
            if existing_passport.exists():
                saved = _load_json(existing_passport)
                if saved.get("candidate") != candidate:
                    raise AdmissionError("Ідентифікатор паспорта вже використано з іншими даними.")
                if table_row[period] != str(candidate.get("value")):
                    raise AdmissionError("Повтор паспорта не відповідає клітинці таблиці.")
                if not any(row["code"] == candidate["code"] and row["period"] == period
                           and row["value"] == str(candidate["value"])
                           for row in lineage_rows):
                    raise AdmissionError("Повтор паспорта не має відповідного походження.")
                repeat_gap = [row for row in gap_rows
                              if row.get("code") == candidate["code"]
                              and row.get("layer") == "catalog"]
                if (len(repeat_gap) != 1
                        or period in repeat_gap[0]["missing_periods"].split(";")):
                    raise AdmissionError("Повтор паспорта не узгоджується з переліком прогалин.")
                _log(root, attempt_id, "idempotent_repeat", delta=0, cell_count=cell_count)
                return {"status": "already_admitted", "delta": 0, "catalog_cells": cell_count}
            if table_row[period]:
                raise AdmissionError(
                    f"Клітинка {candidate['code']}/{period} вже заповнена; дубль заборонений."
                )
            _, catalog_rows = _read_csv(root / CATALOG, delimiter="|")
            catalog_matches = [row for row in catalog_rows if row.get("code") == candidate.get("code")]
            if len(catalog_matches) != 1:
                raise AdmissionError("Показник відсутній або задубльований у каталозі.")
            _verify_candidate(root, candidate, table_row, catalog_matches[0])
            if period not in period_columns:
                raise AdmissionError("Період не є календарною колонкою таблиці.")
            if any(row["code"] == candidate["code"] and row["period"] == period
                   for row in lineage_rows):
                raise AdmissionError("Походження для цієї клітинки вже існує.")
            matching_gaps = [row for row in gap_rows
                             if row.get("code") == candidate["code"]
                             and row.get("layer") == "catalog"]
            if len(matching_gaps) != 1:
                raise AdmissionError("Рядок прогалин відсутній або задубльований.")
            gap = matching_gaps[0]
            missing_periods = gap["missing_periods"].split(";")
            if period not in missing_periods:
                raise AdmissionError("Клітинка відсутня у переліку прогалин.")
            if (int(gap["missing"]) != len(missing_periods)
                    or int(gap["filled"]) != int(table_row["filled"])):
                raise AdmissionError("Зіпсовані лічильники у переліку прогалин.")
            if int(table_row["filled"]) == 0:
                summary["catalog_nonempty"] = nonempty_count + 1
            table_row[period] = str(candidate["value"])
            table_row["filled"] = str(int(table_row["filled"]) + 1)
            filled_pct = (Decimal(table_row["filled"]) * 100
                          / Decimal(table_row["expected"])).quantize(
                              Decimal("0.000001"), rounding=ROUND_HALF_UP)
            table_row["filled_pct"] = format(filled_pct, "f")
            # confirmed is intentionally never changed by an automated admission.
            summary["catalog_cells"] = cell_count + 1
            gap["missing_periods"] = ";".join(p for p in missing_periods if p != period)
            gap["filled"] = str(int(gap["filled"]) + 1)
            gap["missing"] = str(int(gap["missing"]) - 1)
            lineage = {
                "code": candidate["code"],
                "period": period,
                "value": str(candidate["value"]),
                "unit": candidate["unit"],
                "source": "; ".join(source["url"] for source in candidate["sources"]),
                "status": candidate["status"],
                "snapshot_date": candidate["reviewed_at"][:10],
                "vintage_warning": candidate.get("limitations", ""),
            }
            lineage_rows.append(_csv_row(lineage_header, lineage))
            saved_passport = {
                "candidate": candidate,
                "admission": {
                    "expected_head": expected_head,
                    "admitted_at": _utc_now(),
                    "delta": 1,
                    "confirmed_increment": 0,
                    "table_cell": f"{candidate['code']}/{period}",
                },
            }
            files = {
                TABLE: _write_csv(table_header, table_rows),
                SUMMARY: (json.dumps(summary, ensure_ascii=False, indent=2) + "\n").encode(),
                GAPS: _write_csv(gaps_header, gap_rows),
                LINEAGE: _write_csv(lineage_header, lineage_rows),
                passport_path: (json.dumps(saved_passport, ensure_ascii=False, indent=2) + "\n")
                .encode(),
            }
            before[passport_path] = _digest(b"")
            _log(root, attempt_id, "validated", code=candidate["code"], period=period,
                 sources=len(candidate["sources"]), previous_catalog_cells=cell_count)
            _stage_and_replace(root, expected_head, files, before)
            _log(root, attempt_id, "admitted", delta=1, catalog_cells=cell_count + 1,
                 confirmed_increment=0, cell=f"{candidate['code']}/{period}")
            return {"status": "admitted", "delta": 1, "catalog_cells": cell_count + 1}
    except Exception as exc:
        _log(root, attempt_id, "rejected", reason=str(exc))
        raise


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Система рецензованого допуску таблиці №1.")
    commands = parser.add_subparsers(dest="command", required=True)
    gaps_parser = commands.add_parser("gaps", help="Показати порожні клітинки.")
    gaps_parser.add_argument("--root", type=Path, default=Path.cwd())
    fetch_parser = commands.add_parser("fetch", help="Зберегти першоджерело та SHA-256.")
    fetch_parser.add_argument("url")
    fetch_parser.add_argument("archive_path")
    fetch_parser.add_argument("--root", type=Path, default=Path.cwd())
    admit_parser = commands.add_parser("admit", help="Перевірити паспорт і внести одну клітинку.")
    admit_parser.add_argument("passport", type=Path)
    admit_parser.add_argument("--root", type=Path, default=Path.cwd())
    admit_parser.add_argument("--expected-head", required=True)
    args = parser.parse_args()
    try:
        if args.command == "gaps":
            print(json.dumps(discover_gaps(args.root), ensure_ascii=False, indent=2))
        elif args.command == "fetch":
            print(json.dumps(fetch_and_archive(args.root, args.url, args.archive_path),
                             ensure_ascii=False, indent=2))
        else:
            result = admit(args.root, json.loads(args.passport.read_text(encoding="utf-8")),
                           args.expected_head)
            print(json.dumps(result, ensure_ascii=False))
    except (AdmissionError, OSError, json.JSONDecodeError) as exc:
        parser.exit(1, f"Відмовлено: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
