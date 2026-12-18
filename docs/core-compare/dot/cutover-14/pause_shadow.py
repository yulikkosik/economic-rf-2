"""Offline ANDROID-0156 handoff rehearsal. No API, filesystem write, or authorization."""
from copy import deepcopy
import hashlib
import json
import re

PINNED_BLOB = "093ca0271eb434a58340dc039ada75e3640cafb9"
PLAN = "ANDROID-0156"
SHA = re.compile(r"^[0-9a-f]{64}$")


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()


def json_bytes(obj):
    return (json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",", ":"),
                       allow_nan=False)+"\n").encode("utf-8")


def refuse_duplicates(pairs):
    result={}
    for key,val in pairs:
        if key in result:
            raise ValueError("ambiguous JSON")
        result[key]=val
    return result


def read(raw):
    if not isinstance(raw,bytes):
        raise ValueError("byte-preserving rehearsal requires bytes")
    return json.loads(raw,object_pairs_hook=refuse_duplicates)


def plan_pause(original, rehearsal_receipts_sha):
    """Construct shadow and manifest in memory; does not approve pausing any process."""
    if git_blob(original)!=PINNED_BLOB or not SHA.fullmatch(rehearsal_receipts_sha):
        raise ValueError("wrong source snapshot or missing rehearsal receipt fingerprint")
    old=read(original)
    plan=old["plans"]["android"]
    if (plan["id"],plan["owner"],plan["status"])!=(PLAN,"android","ПРАЦЮЄ"):
        raise ValueError("unexpected source reservation")
    if not isinstance(plan.get("paused_plan"),dict) or plan["paused_plan"].get("id")!="ANDROID-0063":
        raise ValueError("nested checkpoint cannot be verified")
    if any(r.get("id")==PLAN for r in old["history"]):
        raise ValueError("plan id already present in history")
    shadow=deepcopy(old)
    shadow["plans"]["android"]=None
    archived=deepcopy(plan)
    archived["status"]="ПРИЗУПИНЕНО / ПЕРЕДАНО"
    shadow["history"].append(archived)
    shadow_bytes=json_bytes(shadow)
    manifest={"version":1,"mode":"rehearsal_only","authorizes_write":False,
              "plan_id":PLAN,"source_blob":PINNED_BLOB,"source_sha256":sha256(original),
              "shadow_sha256":sha256(shadow_bytes),"plan_sha256":sha256(json_bytes(plan)),
              "rehearsal_receipts_sha256":rehearsal_receipts_sha}
    return shadow_bytes,manifest


def restore_bytes(current_shadow, candidate_manifest, immutable_backup, receipts_now):
    """Return original test bytes only if both exact inputs still match the rehearsal."""
    proposed,expected=plan_pause(immutable_backup,receipts_now)
    if expected!=candidate_manifest or current_shadow!=proposed:
        raise ValueError("shadow, original, or receipt state changed; refuse to restore")
    return immutable_backup
