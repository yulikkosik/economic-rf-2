#!/usr/bin/env python3
"""Local prototype for #65. Read pinned Engie policy and write a test receipt on this host."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat
import sys
import uuid
import role_worker as engie

HERE=Path(__file__).resolve().parent
ROOT=HERE/"shared-test-memory"
STATE="candidate.json"
LIMIT=4096

@contextmanager
def directory():
    d=os.open(ROOT, os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        st=os.fstat(d)
        if st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise ValueError("test folder must be private to this worker installation")
        yield d
    finally:
        os.close(d)

def load(d):
    fd=os.open(STATE,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=d)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.geteuid():
            raise ValueError("not an owned regular test file")
        raw=f.read(LIMIT+1)
    if len(raw)>LIMIT:
        raise ValueError("test file too large")
    state=json.loads(raw,object_pairs_hook=engie.pairs)
    if set(state) != {"schema","revision","task","receipt"} or state["schema"]!="engie-local-test/v1" or \
            type(state["revision"]) is not int or state["revision"] not in (0,1):
        raise ValueError("unsupported state")
    engie.task(engie.canonical(state["task"]))
    if (state["receipt"] is None) != (state["revision"]==0):
        raise ValueError("revision and receipt disagree")
    return state

def record(expected):
    with directory() as d:
        lock=os.open("candidate.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600,dir_fd=d)
        try:
            st=os.fstat(lock)
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1:
                raise ValueError("unexpected lock file")
            fcntl.flock(lock,fcntl.LOCK_EX)
            state=load(d)
            if expected!=0 or state["revision"]!=expected:
                raise ValueError("stale or already written")
            policy=engie.policy(HERE/"pinned-public-ENGIE.md")
            # The local candidate deliberately does NOT call engie.main() or fake
            # the GitHub deployment identity; only the pinned role validators run.
            state["receipt"]={"role":"engie","task_id":state["task"]["task_id"],
                              "policy_commit":engie.POLICY_COMMIT,
                              "policy_sha256":engie.sha(policy),
                              "result":"local_memory_validated_only","network":False,
                              "production_writes":0}
            state["revision"]=1
            temporary="candidate-"+uuid.uuid4().hex+".tmp"
            tmp=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=d)
            try:
                with os.fdopen(tmp,"wb") as f:
                    f.write(engie.canonical(state)+b"\n")
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(temporary,STATE,src_dir_fd=d,dst_dir_fd=d)
                os.fsync(d)
            finally:
                try: os.unlink(temporary,dir_fd=d)
                except FileNotFoundError: pass
            return state["receipt"]
        finally:
            os.close(lock)

def main():
    try:
        if sys.argv[1:]==["read"]:
            with directory() as d:
                result=load(d)
        elif sys.argv[1:]==["record","0"]:
            result=record(0)
        else:
            raise ValueError("unsupported invocation")
        print(engie.canonical(result).decode())
        return 0
    except (OSError,ValueError,TypeError,KeyError):
        print("rejected",file=sys.stderr)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
