"""Offline integration of 07 checkout observations and 08 receipt binding."""
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from test_bind_proof_pair import fixture
from bind_proof_pair import bind_registered_pair, bind_pair


def check(i):
    args = fixture(0)
    pins, observations = args[1:3]
    registry = {("writer", 10, 1, 50): sha256(b"0:writer").hexdigest(),
                ("verifier", 11, 1, 51): sha256(b"0:verifier").hexdigest()}
    role = ("writer", "verifier")[i % 2]
    record = observations[i % 2]
    if i < 2:
        del pins[role]["evidence_id"]
        if i:
            observations.reverse()
    elif i < 4:
        record["file_sha256"] = pins[role]["file_sha256"]
        pins[role] = record
    elif i < 6:
        pins[role]["role"] = "writer" if role == "verifier" else "verifier"
    elif i < 8:
        pins[role]["evidence_id"] = record["evidence_id"] = "f" * 64
    else:
        key = next(k for k in registry if k[0] == role)
        registry[(*key[:3], 999)] = registry.pop(key)
    used = {("marker",)}
    before = used.copy()
    if 2 <= i < 6:
        assert not bind_pair(*args, used)["accepted"] and used == before
    result = bind_registered_pair(*args, used, trusted_ids=registry)
    assert result == dict(accepted=i < 2, runtime_verified=False), i
    if i < 2:
        assert len(used - before) == 4 and "evidence_id" not in pins[role]
    else:
        assert used == before
    return i + 1


if __name__ == "__main__":
    with ProcessPoolExecutor(max_workers=10) as pool:
        print("Passed:", list(pool.map(check, range(10))))
