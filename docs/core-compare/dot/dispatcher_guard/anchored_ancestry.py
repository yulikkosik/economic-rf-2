"""Bounded ancestry for a known, linear, isolated dispatcher Git ref only."""
import re

SHA = re.compile(r"^[0-9a-f]{40}$")


def _anchored_line(descendant, anchor, parents, limit):
    """Require a short, linear history ending at the reviewed anchor."""
    if not all(isinstance(v, str) and SHA.fullmatch(v) for v in (descendant, anchor)):
        raise ValueError("invalid sandbox ref digest")
    if type(limit) is not int or not 1 <= limit <= 64:
        raise ValueError("invalid isolated ancestry budget")
    seen = set()
    node = descendant
    for _ in range(limit + 1):
        if node in seen:
            raise ValueError("repeated node in supposedly linear sandbox ancestry")
        seen.add(node)
        if node == anchor:
            return seen
        links = parents(node)
        if len(links) != 1 or not isinstance(links[0], str) or not SHA.fullmatch(links[0]):
            raise ValueError("sandbox history left the expected linear route")
        node = links[0]
    raise ValueError("sandbox ancestry did not reach the reviewed anchor in budget")


def anchored_ancestor(ancestor, descendant, anchor, parents, limit=32):
    """Read-only ancestry check for the evidence collector, not a CAS verdict."""
    if not isinstance(ancestor, str) or not SHA.fullmatch(ancestor):
        raise ValueError("invalid ancestor digest")
    return ancestor in _anchored_line(descendant, anchor, parents, limit)


def anchored_attempt(candidate, descendant, anchor, parents, limit=32):
    """Classify an attempted single-parent CAS without treating a rewrite as conflict."""
    if not isinstance(candidate, str) or not SHA.fullmatch(candidate):
        raise ValueError("invalid candidate digest")
    links = parents(candidate)
    if len(links) != 1 or not isinstance(links[0], str) or not SHA.fullmatch(links[0]):
        raise ValueError("attempt did not have one verifiable expected parent")
    expected = links[0]
    line = _anchored_line(descendant, anchor, parents, limit)
    if expected not in line:
        raise ValueError("reviewed base alone cannot prove a conflict after possible rewrite")
    return candidate in line
