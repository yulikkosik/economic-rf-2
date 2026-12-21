#!/usr/bin/env python3
"""Read-only disposition for local-first staging. Never grants, writes or dispatches."""
from dataclasses import replace, dataclass
import re
import json

def hex_value(value,size):
    return isinstance(value,str) and len(value)==size and re.fullmatch(r"[0-9a-f]+",value) is not None

@dataclass(frozen=True)
class Facts:
    staged_commit: str
    source_commit: str
    staged_v7_blob: str
    source_v7_blob: str
    dispatcher_callee: str | None
    approved_count: int | None
    prior_writer_frozen: bool | None
    only_new_writer_verified: bool | None
    active_overlap: bool | None
    backup_scope: str
    backup_snapshot: str | None
    restored_snapshot: str | None
    expected_backup_hash: str | None
    restored_backup_hash: str | None

def disposition(f):
    blockers=[]
    if not hex_value(f.source_commit,40) or f.staged_commit!=f.source_commit:
        blockers.append("staged_snapshot_not_current")
    if not hex_value(f.source_v7_blob,40) or f.staged_v7_blob!=f.source_v7_blob:
        blockers.append("v7_snapshot_mismatch")
    if not hex_value(f.dispatcher_callee,40):
        blockers.append("missing_verified_dispatcher_entry")
    if type(f.approved_count) is not int or f.approved_count<0:
        blockers.append("queue_result_unknown")
    elif f.approved_count!=0:
        blockers.append("approved_queue_not_empty_for_switch")
    if f.prior_writer_frozen is not True:
        blockers.append("old_writer_not_proven_frozen")
    if f.only_new_writer_verified is not True:
        blockers.append("sole_writer_not_proven")
    if f.active_overlap is not False:
        blockers.append("overlap_not_excluded")
    if f.backup_scope!="authoritative_cutover":
        blockers.append("backup_fixture_only_or_unknown")
    if not hex_value(f.backup_snapshot,40) or f.backup_snapshot!=f.source_commit or f.restored_snapshot!=f.backup_snapshot:
        blockers.append("restore_watermark_mismatch")
    if not hex_value(f.expected_backup_hash,64) or f.restored_backup_hash!=f.expected_backup_hash:
        blockers.append("restore_not_matched_to_external_digest")
    return {"decision":"hold" if blockers else "eligible_for_human_review_only",
            "blockers":blockers,"can_write":False,"can_dispatch":False}

def tests():
    a,b,c,h="a"*40,"b"*40,"c"*40,"f"*64
    good=Facts(a,a,b,b,c,0,True,True,False,"authoritative_cutover",a,a,h,h)
    reject=[
        dict(staged_commit=b),dict(source_commit="main"),dict(source_v7_blob=c),
        dict(dispatcher_callee=None),dict(dispatcher_callee="f"*39),dict(approved_count=None),
        dict(approved_count=False),dict(approved_count=1),dict(prior_writer_frozen=1),
        dict(prior_writer_frozen=False),dict(only_new_writer_verified=None),
        dict(active_overlap=True),dict(active_overlap=None),dict(backup_scope="synthetic"),
        dict(backup_snapshot=b),dict(restored_backup_hash=None),dict(expected_backup_hash=None)]
    assert disposition(good)=={"decision":"eligible_for_human_review_only","blockers":[],"can_write":False,"can_dispatch":False}
    for patch in reject:
        got=disposition(replace(good,**patch))
        assert got["decision"]=="hold" and not got["can_write"] and not got["can_dispatch"]
    return len(reject)+1
