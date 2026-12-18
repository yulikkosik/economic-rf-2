"""Read the existing project rule, then gate a candidate server report."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Kyiv")
MARKER = ("Формат звітів власнику: в останньому рядку лише HH:MM за Києвом, "
          "без пояснювального заголовка, орієнтир перевірки, не гарантія завершення.")
RULE = "report.last_line.kyiv_check_time"


class Reject(ValueError):
    pass


def load_policy(path, expected_git_blob):
    data = path.read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\x00" + data).hexdigest()
    if blob != expected_git_blob:
        raise Reject("policy_revision_mismatch")
    if data.decode("utf-8").count(MARKER) != 1:
        raise Reject("policy_rule_missing_or_ambiguous")
    return blob


def parse_timestamp(value):
    try:
        ts = datetime.fromisoformat(value)
        if ts.utcoffset() is None:
            raise ValueError()
    except (TypeError, ValueError):
        raise Reject("timestamp_requires_offset") from None
    return ts


def verify(text, checked_at, next_check):
    checked = parse_timestamp(checked_at)
    until = parse_timestamp(next_check)
    if until < checked:
        raise Reject("next_check_is_in_the_past")
    lines = text.rstrip("\n").split("\n")
    footer = lines[-1]
    if len(lines) < 2 or not any(line.strip() for line in lines[:-1]):
        raise Reject("report_body_missing")
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", footer):
        raise Reject("footer_not_plain_hh_mm")
    if footer != until.astimezone(TZ).strftime("%H:%M"):
        raise Reject("footer_does_not_match_kyiv_check_time")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--policy", type=Path, required=True)
    p.add_argument("--blob", required=True)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--mode", choices=["manual", "automatic"], required=True)
    p.add_argument("--checked-at", required=True)
    p.add_argument("--next-check", required=True)
    a = p.parse_args()
    event = {"rule": RULE, "mode": a.mode, "expected_policy_blob": a.blob}
    try:
        event["policy_blob"] = load_policy(a.policy, a.blob)
        verify(a.report.read_text(encoding="utf-8"), a.checked_at, a.next_check)
    except Reject as e:
        print(json.dumps(dict(event, status="blocked", reason=str(e))))
        return 1
    except (OSError, UnicodeError):
        print(json.dumps(dict(event, status="blocked", reason="required_input_unreadable")))
        return 1
    print(json.dumps(dict(event, status="passed")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
