"""Confirm one already attempted write. Accept no write callback."""
import re
import time

SHA = re.compile(r"^[0-9a-f]{40}$")
DELAYS = (0.0, 0.25, 0.75, 1.50)
BUDGET_SECONDS = 8.0


def confirm_write(expected, read_head, prove_ancestor, report, *, transient=(),
                  now=time.monotonic, wait=time.sleep):
    if not isinstance(expected, str) or not SHA.fullmatch(expected):
        raise ValueError("malformed candidate SHA")
    deadline = now() + BUDGET_SECONDS
    for delay in DELAYS:
        if deadline - now() <= delay:
            break
        if delay:
            wait(delay)
        if now() >= deadline:
            break
        try:
            observed = read_head(deadline)
            if not isinstance(observed, str) or not SHA.fullmatch(observed):
                raise ValueError("malformed observed SHA")
            report(expected, observed, "read")
            if observed == expected or prove_ancestor(expected, observed, deadline):
                if now() < deadline:
                    return True
        except transient as err:
            report(expected, None, type(err).__name__)
    report(expected, None, "unconfirmed")
    return False
