"""Pure review fixtures: no I/O, dispatch or permission to retry."""
from dataclasses import dataclass
import hashlib
import json
import re

def hex_id(v, n):
    return isinstance(v, str) and len(v) == n and bool(re.fullmatch("[0-9a-f]+", v)) and v != "0"*n

@dataclass(frozen=True)
class Intent:
    repository: str
    ref: str
    parent: str
    candidate: str
    payload: str
    operation: str

@dataclass(frozen=True)
class Evidence:
    repository: str
    ref: str
    observed_head: str
    identity: Intent | None
    relation: str
    authoritative: bool
    explicit_rejection: bool = False

def classify_write(intent, proof):
    """Consumes observations from an independently authenticated reader.
    No automatic retry on any result; rejected means request fresh admission.
    """
    if not isinstance(intent, Intent) or not isinstance(proof, Evidence):
        return "hold"
    if not intent.repository or not intent.ref.startswith("refs/heads/") or not intent.operation:
        return "hold"
    if not (hex_id(intent.parent,40) and hex_id(intent.candidate,40) and hex_id(intent.payload,64)) or intent.parent == intent.candidate:
        return "hold"
    if proof.authoritative is not True or (proof.repository, proof.ref) != (intent.repository, intent.ref):
        return "hold"
    if not hex_id(proof.observed_head,40) or proof.identity != intent:
        return "hold"
    if proof.relation == "exact" and proof.observed_head == intent.candidate and proof.explicit_rejection is False:
        return "applied"
    if proof.relation == "verified_ancestor" and proof.observed_head not in {intent.parent,intent.candidate} and proof.explicit_rejection is False:
        return "applied"
    if proof.relation == "unchanged" and proof.observed_head == intent.parent and proof.explicit_rejection is True:
        return "not_applied_needs_fresh_admission"
    return "hold"

def unique_pairs(seq):
    out = {}
    for key, value in seq:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out

def reject_number(token):
    raise ValueError("nonstandard JSON number")

def review_references(registry, pinned_files):
    """Proposed reference-only v0. Does not validate methodology or authorize any run."""
    if not isinstance(registry, dict) or type(registry.get("version")) is not int or registry["version"] != 1:
        raise ValueError("invalid registry")
    rows=registry.get("approved")
    if not isinstance(rows,list) or not 0 <= len(rows) <= 10:
        raise ValueError("invalid approved")
    seen_paths=set()
    seen_ids=set()
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"path","sha256"}:
            raise ValueError("unsupported reference shape")
        path, digest=row["path"],row["sha256"]
        if not isinstance(path,str) or not re.fullmatch(r"data/admission_queue/passports/[A-Za-z0-9_-]{1,96}\.json",path) or path in seen_paths:
            raise ValueError("path rejected")
        body=pinned_files.get(path)
        if not hex_id(digest,64) or not isinstance(body,bytes) or not 0<len(body)<=65536 or hashlib.sha256(body).hexdigest()!=digest:
            raise ValueError("missing/mismatched content")
        d=json.loads(body,object_pairs_hook=unique_pairs,parse_constant=reject_number)
        review=d.get("review") if isinstance(d,dict) else None
        if not isinstance(review,dict) or review.get("decision")!="approved_research_only" or not isinstance(review.get("reviewer"),str) or not review["reviewer"].strip():
            raise ValueError("review reference missing")
        ident=d.get("id")
        if not isinstance(ident,str) or not re.fullmatch("[A-Za-z0-9_-]{1,96}",ident) or ident in seen_ids:
            raise ValueError("duplicate/invalid ID")
        seen_paths.add(path)
        seen_ids.add(ident)
    return {"reviewable_refs":len(seen_paths),"dispatch_authorized":False}
