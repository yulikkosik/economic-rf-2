from test_bind_proof_pair import fixture, bind_pair, sha256
from concurrent.futures import ProcessPoolExecutor
import json

def check(i):
    x = fixture(0)
    u = {("marker",)}
    role = "verifier"
    if i == 1:
        x[2].reverse()
    elif i == 2:
        x[2][1]["evidence_id"] = x[1][role]["evidence_id"] = x[2][0]["evidence_id"]
    elif i == 3:
        u.add(("evidence", x[2][1]["evidence_id"]))
    elif i == 4:
        u.add(("job", 10, 1, 50))
    elif i == 5:
        x[2][0]["file_bytes"] += b"x"
    elif i == 6:
        x[0]["github"][role]["job"]["conclusion"] = "cancelled"
    else:
        raw, summary = x[3][role].splitlines()
        data = json.loads(raw)
        if i == 7:
            data["receipt_sha256"] = "f"*64
        elif i == 8:
            data["rows_before"] = True
        elif i == 9:
            data["probe_rows_after"] = 0.0
        elif i == 10:
            data["nonce_sha256"] = "e"*64
        new = json.dumps(data).encode() + b"\n" + summary + b"\n"
        x[3][role] = new
        x[4][role]["step_excerpt_sha256"] = x[5][role] = sha256(new).hexdigest()
    before = u.copy()
    result = bind_pair(*x, u)
    ok = result == dict(accepted=i == 1, runtime_verified=False)
    return i, ok and (len(u-before) == 4 if i == 1 else u == before)

if __name__ == "__main__":
    with ProcessPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(check, range(1, 11)))
    print(results)
    if not all(ok for _, ok in results):
        raise SystemExit(1)
