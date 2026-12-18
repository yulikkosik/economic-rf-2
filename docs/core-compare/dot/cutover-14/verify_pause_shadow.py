"""Offline history-preserving cutover rehearsal; never updates a real register."""
import argparse
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys

from pause_shadow import plan_pause, restore_bytes, json_bytes, read, git_blob, sha256

FINGERPRINT = sha256(b"simulation: no live acknowledgment or receipts checked")


def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec)
    sys.modules[name]=m
    spec.loader.exec_module(m)
    return m


def blocked(fn, label):
    try:
        fn()
    except ValueError:
        print("PASS blocked",label)
    else:
        raise AssertionError(label+" should be blocked")


def main(original, new_core, gate_path, old_core=None):
    original=original.read_bytes()
    proposed,manifest=plan_pause(original,FINGERPRINT)
    old=read(original)
    new=read(proposed)
    expected=deepcopy(old)
    record=expected["plans"]["android"]
    expected["plans"]["android"]=None
    expected["history"].append({**record,"status":"ПРИЗУПИНЕНО / ПЕРЕДАНО"})
    assert new==expected
    assert {**new["history"][-1],"status":record["status"]}==old["plans"]["android"]
    assert new["history"][:-1]==old["history"]
    assert manifest["authorizes_write"] is False
    print("PASS complete reservation and nested checkpoint preserved; only the shadow representation differs")
    assert restore_bytes(proposed,manifest,original,FINGERPRINT)==original
    print("PASS immutable backup round-trip, byte-for-byte")
    changed=deepcopy(new)
    changed["history"].append({"id":"TEST-LATER-RECEIPT"})
    blocked(lambda:restore_bytes(json_bytes(changed),manifest,original,FINGERPRINT),"new history")
    changed=deepcopy(new)
    changed["plans"]["android"]={**record,"id":"TEST-CONCURRENT"}
    blocked(lambda:restore_bytes(json_bytes(changed),manifest,original,FINGERPRINT),"new reservation")
    blocked(lambda:restore_bytes(proposed,manifest,original,sha256(b"synthetic receipt changed")),"new receipt fingerprint")
    blocked(lambda:plan_pause(original+b" ",FINGERPRINT),"wrong backup revision")
    names=[("dual",new_core)]
    if old_core is not None:
        names.append(("legacy",old_core))
    for name,path in names:
        core=module(name+"_core",path)
        core.validate_v7(old)
        core.validate_v7(new)
        print("PASS",name,"reader accepts both snapshots")
    g=module("gate_check",gate_path)
    actual=g.review(original,git_blob(original))
    shadow=g.review(proposed,git_blob(proposed))
    assert actual["verdict"]=="blocked" and actual["active_slots"]==["ANDROID-0156"]
    assert shadow["verdict"]=="blocked" and not shadow["active_slots"]
    assert actual["authorizes_write"] is False and shadow["authorizes_write"] is False
    print("PASS gate denies the actual state and even the proposed shadow without signed evidence")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original",type=Path)
    parser.add_argument("new_core",type=Path)
    parser.add_argument("gate",type=Path)
    parser.add_argument("--old-core",type=Path)
    a=parser.parse_args()
    main(a.original,a.new_core,a.gate,a.old_core)
