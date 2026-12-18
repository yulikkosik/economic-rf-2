"""Bounded ancestry for a known, linear, isolated dispatcher Git ref only."""
import re

SHA = re.compile(r"^[0-9a-f]{40}$")


def anchored_ancestor(ancestor, descendant, anchor, parents, limit=32):
    """A negative answer is valid only after arriving at the exact reviewed anchor."""
    if not all(isinstance(v, str) and SHA.fullmatch(v) for v in (ancestor, descendant, anchor)):
        raise ValueError("invalid sandbox ref digest")
    if type(limit) is not int or not 1 <= limit <= 64:
        raise ValueError("invalid isolated ancestry budget")
    seen = set()
    found = False
    node = descendant
    for _ in range(limit + 1):
        if node in seen:
            raise ValueError("repeated node in supposedly linear sandbox ancestry")
        seen.add(node)
        found = found or node == ancestor
        if node == anchor:
            return found
        links = parents(node)
        if len(links) != 1 or not isinstance(links[0], str) or not SHA.fullmatch(links[0]):
            raise ValueError("sandbox history left the expected linear route")
        node = links[0]
    raise ValueError("sandbox ancestry did not reach the reviewed anchor in budget")
