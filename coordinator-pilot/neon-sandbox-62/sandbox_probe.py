"""One-shot synthetic receipt against the separately provisioned ephemeral Neon branch."""
import hashlib
import json
import os
import re
import subprocess
import sys

HOST_SHA = "218c813035140173da3a457bad43e50ade6acfbf1396d8035f793e295fa0fb58"
NONCE = "6cf2350ec9a26c8f38bbcd190e945856"
MARKER = "core62-sandbox-20261221"
DIGEST = hashlib.sha256(b"CORE62 disposable sandbox only").hexdigest()
VISIT = f"{int(NONCE,16)^1:032x}"
IMG = "docker.io/library/postgres@sha256:5bf055c7e002b432aea71501b03b09c53097f68e4456a87529efb48637fae579"
IDENTITY = r"""
SELECT session_user=:'role' AND current_user=:'role'
 AND current_database()='neondb'
 AND EXISTS (SELECT 1 FROM dot_sandbox_62.sandbox_identity WHERE marker=:'marker') AS admitted \gset
\if :admitted
\else
\quit
\endif
"""
PREFLIGHT = IDENTITY + r"""
SELECT 'SANDBOX:' || EXISTS(SELECT 1 FROM dot_sandbox_62.receipt WHERE nonce=:'nonce' OR nonce=:'visit');
"""
WRITER = IDENTITY + r"""
BEGIN;
SET LOCAL synchronous_commit = on;
INSERT INTO dot_sandbox_62.receipt (nonce,payload_digest)
VALUES (:'nonce',:'digest')
RETURNING 'STAGED:' || pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(receipt::text,'UTF8')),'hex');
COMMIT;
SELECT 'COMMITTED';
"""
LOOKUP = r"""
SELECT 'OBSERVED:' || count(*) || ':' ||
 coalesce(min(pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(receipt::text,'UTF8')),'hex')), '') || ':' ||
 (SELECT count(*) FROM dot_sandbox_62.receipt WHERE nonce=:'visit')
 FROM dot_sandbox_62.receipt WHERE nonce=:'nonce' AND payload_digest=:'digest';
"""
READER = IDENTITY + LOOKUP + r"""
BEGIN READ WRITE;
\set ON_ERROR_STOP off
INSERT INTO dot_sandbox_62.receipt(nonce,payload_digest) VALUES (:'visit',:'digest');
\set denied_state :SQLSTATE
\set ON_ERROR_STOP on
ROLLBACK;
SELECT 'DENIAL:' || :'denied_state';
""" + LOOKUP

def invoke(host, role, pwd, script):
    env = {k: os.environ[k] for k in ("PATH","HOME") if k in os.environ}
    pg = dict(PGHOST=host, PGUSER=role, PGDATABASE="neondb", PGPASSWORD=pwd,
              PGCONNECT_TIMEOUT="6", PGSSLMODE="verify-full", PGSSLROOTCERT="/run/sandbox-ca.crt",
              PGOPTIONS="-c statement_timeout=8000 -c lock_timeout=3000 -c search_path=pg_catalog", LC_ALL="C")
    argv = ["docker","run","--rm","--pull=never","-i","--mount",
            "type=bind,source=/etc/ssl/certs/ca-certificates.crt,target=/run/sandbox-ca.crt,readonly"]
    for k in pg:
        argv += ["-e",k]
    argv += [IMG, "psql", "-XqAtw", "-v", "ON_ERROR_STOP=1", "-v",f"role={role}",
             "-v",f"marker={MARKER}","-v",f"nonce={NONCE}","-v",f"visit={VISIT}","-v",f"digest={DIGEST}"]
    p = subprocess.run(argv, env={**env,**pg}, input=script.encode("ascii"), capture_output=True, timeout=30)
    if p.returncode:
        raise RuntimeError("sandbox psql failed or outcome unknown; do not retry")
    return p.stdout

def run():
    bundle = json.loads(os.environ.pop("SANDBOX_BUNDLE"))
    if not isinstance(bundle,dict) or set(bundle)!={"host","db","w","r"}:
        raise ValueError("wrong sandbox secret shape")
    host, db, w, r = (bundle[k] for k in ("host","db","w","r"))
    if (db!="neondb" or not isinstance(host,str)
        or not re.fullmatch(r"ep-[a-z0-9-]+\.[a-z0-9.-]+\.neon\.tech",host)
        or "-pooler." in host or hashlib.sha256(host.encode("ascii")).hexdigest()!=HOST_SHA
        or not all(isinstance(k,str) and 8<=len(k)<=150 for k in (w,r)) or w==r):
        raise ValueError("sandbox endpoint or roles do not match")
    reader="dot_sbx62_reader_1221"
    if invoke(host,reader,r,PREFLIGHT)!=b"SANDBOX:false\n":
        raise RuntimeError("sandbox identity and fresh synthetic inputs not proven")
    print("PASS TLS and sandbox identity preflight; fixed nonce unused",flush=True)
    x=invoke(host,"dot_sbx62_writer_1221",w,WRITER)
    m=re.fullmatch(rb"STAGED:([a-f0-9]{64})\nCOMMITTED\n",x)
    if not m:
        raise RuntimeError("commit evidence unavailable; do not retry")
    expected=b"OBSERVED:1:"+m[1]+b":0\n"
    if invoke(host,reader,r,READER)!=expected+b"DENIAL:42501\n"+expected:
        raise RuntimeError("separate read or INSERT denial not proven; do not retry")
    print("PASS isolated Neon: one synthetic row, independent matching read, INSERT denied (42501)")
    print("PASS reader attempted row absent before and after rollback")
    print("sandbox receipt sha256="+m[1].decode("ascii"))

if __name__=="__main__":
    try:
        run()
    except Exception:
        print("Sandbox check stopped; reconcile read-only before any next test.", file=sys.stderr)
        sys.exit(1)
