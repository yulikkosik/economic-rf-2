"""Read-only offline comparison of independently sourced GitHub App evidence."""
import argparse
import json
from pathlib import Path
import re
import sys

OWNER, REPO = "yulikkosik", "yulikkosik/economic-rf-2"
PERMISSIONS = {"metadata": "read", "pull_requests": "write"}


class Hold(ValueError):
    pass


def require(ok, why):
    if not ok:
        raise Hold(why)


def shape(obj, fields):
    return type(obj) is dict and set(obj) == set(fields.split())


def numeric(value):
    return type(value) is int and 0 < value < 2**63


def match_id(value, expected):
    return numeric(value) and value == expected


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def verify(expected, observed):
    require(shape(expected, "app_id app_slug installation_id bot_actor_id repository_id owner_id"), "expected_schema")
    require(all(numeric(expected[k]) for k in expected if k != "app_slug")
            and type(expected["app_slug"]) is str
            and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", expected["app_slug"]), "expected_identity_missing")
    require(shape(observed, "registration app installation inventory bot"), "evidence_schema")
    registration, app, installation, inventory, bot = [observed[k] for k in
                                                       ("registration","app","installation","inventory","bot")]
    require(shape(registration, "app_id private webhook_active")
            and match_id(registration["app_id"], expected["app_id"])
            and registration["private"] is True and registration["webhook_active"] is False,
            "registration_not_private_or_inactive")
    require(shape(app, "id slug owner_id owner_login")
            and match_id(app["id"], expected["app_id"]) and app["slug"] == expected["app_slug"]
            and match_id(app["owner_id"], expected["owner_id"]) and app["owner_login"] == OWNER,
            "app_owner_or_identity_mismatch")
    require(shape(installation, "id app_id app_slug account_id account_login repository_selection suspended_at permissions events")
            and match_id(installation["id"], expected["installation_id"])
            and match_id(installation["app_id"], expected["app_id"]) and installation["app_slug"] == expected["app_slug"]
            and match_id(installation["account_id"], expected["owner_id"]) and installation["account_login"] == OWNER,
            "installation_identity_mismatch")
    require(installation["repository_selection"] == "selected" and installation["suspended_at"] is None
            and installation["permissions"] == PERMISSIONS and installation["events"] == [], "installation_scope_mismatch")
    require(shape(inventory, "installation_id full_installation_scope complete total_count repositories")
            and match_id(inventory["installation_id"], expected["installation_id"])
            and inventory["full_installation_scope"] is True and inventory["complete"] is True
            and match_id(inventory["total_count"], 1)
            and type(inventory["repositories"]) is list and len(inventory["repositories"]) == 1, "repository_inventory_hold")
    selected = inventory["repositories"][0]
    require(shape(selected, "id full_name") and selected["full_name"] == REPO
            and match_id(selected["id"], expected["repository_id"]), "repository_identity_mismatch")
    require(shape(bot, "id login type") and bot["type"] == "Bot"
            and bot["login"] == expected["app_slug"] + "[bot]"
            and match_id(bot["id"], expected["bot_actor_id"]), "bot_identity_mismatch")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--expected", required=True)
    args = cli.parse_args()
    code = 2
    out = {"runtime_verified": False, "sent": False, "launch_authorized": False}
    try:
        raw = sys.stdin.buffer.read(8193)
        with Path(args.expected).open("rb") as f:
            pinned = f.read(4097)
        if not 0 < len(raw) <= 8192 or not 0 < len(pinned) <= 4096:
            raise ValueError("size")
        verify(json.loads(pinned.decode("utf-8"), object_pairs_hook=unique),
               json.loads(raw.decode("utf-8"), object_pairs_hook=unique))
        out["result"] = "offline_app_evidence_consistent"
        code = 0
    except Hold as err:
        out.update(result="hold", reason=str(err))
    except (OSError, ValueError, RecursionError):
        out.update(result="hold", reason="malformed_evidence")
    print(json.dumps(out, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
