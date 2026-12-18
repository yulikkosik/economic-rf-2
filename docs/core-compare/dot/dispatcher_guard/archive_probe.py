"""Run one archived, not-admitted fuel observation through the guarded candidate."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "gemini-pilot"))
from dispatcher import CandidateRequest, IngestionError, dispatch

PERIOD = "2024-09"
CODE = "PETROL_PRICE"
URL = "https://github.com/yulikkosik/economic-rf-2"


def file_hash(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


class ArchivedAdapter:
    def __init__(self, source):
        rows = json.loads(source.read_bytes())
        records = [x for x in rows if x.get("period") == PERIOD]
        if len(records) != 1 or records[0].get("core_admitted") is not False:
            raise ValueError("expected a unique archived candidate explicitly not admitted")
        self.data = json.dumps(records).encode()
        self.fetches = 0

    def candidates(self):
        return iter([CandidateRequest(URL, CODE, PERIOD)])

    def fetch(self, url):
        if url != URL:
            raise ValueError("unexpected archive identifier")
        self.fetches += 1
        return self.data


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("prepare", "replay"))
    p.add_argument("archive", type=Path)
    p.add_argument("table", type=Path)
    p.add_argument("receipt_dir", type=Path)
    a = p.parse_args()
    before = file_hash(a.table)
    adapter = ArchivedAdapter(a.archive)
    folder = a.receipt_dir
    receipt = folder / "dispatch.json"
    args = dict(table_path=a.table, lineage_path=None, output_dir=folder / "out",
                evidence_dir=folder / "evidence", artifact_path=receipt,
                max_candidates=1, max_retries=0)
    if a.mode == "prepare":
        report = dispatch(adapter, **args)
        if report.get("status") != "blocked" or adapter.fetches != 1:
            raise AssertionError("archived incomplete package must stop without admission")
        if report != json.loads(receipt.read_bytes()):
            raise AssertionError("disk receipt differs from returned result")
    else:
        first = file_hash(receipt)
        try:
            dispatch(adapter, **args)
        except IngestionError as error:
            if "existing artifact" not in str(error):
                raise
        else:
            raise AssertionError("replay must stop")
        if file_hash(receipt) != first or adapter.fetches != 0:
            raise AssertionError("replayed a completed archival evaluation")
    if file_hash(a.table) != before or (folder / "out").exists() or (folder / "evidence").exists():
        raise AssertionError("archive check modified the input table or produced admission output")
    print(json.dumps({"mode": a.mode, "status": "blocked", "fetches": adapter.fetches,
                      "canonical_unchanged": True, "receipt_sha256": file_hash(receipt),
                      "reason": json.loads(receipt.read_bytes())["entries"][0].get("error")}))
