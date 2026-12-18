"""Replay one archived already-admitted Brazil mirror observation in scratch only."""
import argparse
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[4]/"gemini-pilot"))
from dispatcher import CandidateRequest, dispatch

PERIOD="2026-11"
CODE="EXPORT"
ARCHIVE="a817c3bca4cb1047382348721fe378b3b38b38224a834367be1f3100303d1152"
HOST="https://api-comexstat.mdic.gov.br/general?language=pt"
UNITS="тис. дол. США"


def digest(content): return hashlib.sha256(content).hexdigest()


def main(raw, metadata, canon):
    source=raw.read_bytes()
    before=canon.read_bytes()
    if digest(source)!=ARCHIVE or hashlib.sha1(b"blob "+str(len(before)).encode()+b"\0"+before).hexdigest()!="82c2148ccdb1528a6587ee73a0831d33444026b5":
        raise AssertionError("unexpected pinned input")
    meta=json.loads(metadata.read_bytes())
    if (meta["raw_sha256"]!=ARCHIVE or meta["url"]!=HOST or meta["payload"]["flow"]!="import"
            or meta["payload"]["filters"]!=[{"filter":"country","values":[676]}]
            or meta["payload"]["metrics"]!=["metricFOB"]):
        raise AssertionError("unexpected source definition")
    dataset=json.loads(source)
    if dataset.get("success") is not True:
        raise AssertionError("source did not report success")
    selected=[r for r in dataset["data"]["list"] if r["year"]=="2026" and r["monthNumber"]=="11"]
    if len(selected)!=1 or selected[0]["country"]!="Rússia":
        raise AssertionError("wrong month or country")
    value=Decimal(selected[0]["metricFOB"])/Decimal(1000)
    with canon.open(encoding="utf-8",newline="") as stream:
        reader=csv.DictReader(stream)
        names=reader.fieldnames
        rows=list(reader)
    row,=[r for r in rows if r["code"]==CODE]
    if row["geography"]!="Бразилія (дзеркальні дані)" or row["unit"]!=UNITS or Decimal(row[PERIOD])!=value:
        raise AssertionError("archived partner measure does not match the existing value")
    # observed_date here is the recorded archive retrieval date, not source publication.
    payload=[dict(indicator=CODE, period=PERIOD, value=str(value), unit=UNITS, frequency="M",
                  source_url=HOST, observed_date=meta["retrieved_utc"][:10],
                  citation="Comex Stat, archived 49394313815, Brazil imports from Russian origin, FOB")]
    class ArchivedTrade:
        def __init__(self): self.fetches=0
        def candidates(self): return iter([CandidateRequest(HOST,CODE,PERIOD)])
        def fetch(self,url):
            assert url==HOST
            self.fetches+=1
            return json.dumps(payload,ensure_ascii=False).encode()
    with tempfile.TemporaryDirectory(prefix="dot-trade-shadow-") as tmp:
        work=Path(tmp)
        def check(adapter,table,folder):
            return dispatch(adapter, table_path=table, lineage_path=None, output_dir=folder/"out",
                            artifact_path=folder/"dispatch.json", evidence_dir=folder/"evidence",
                            max_candidates=1, max_retries=0)
        existing=ArchivedTrade()
        denied=check(existing,canon,work/"duplicate")
        if denied["status"]!="blocked" or (work/"duplicate"/"out").exists():
            raise AssertionError("canonical duplicate was not rejected")
        shadow=work/"shadow.csv"
        row[PERIOD]=""
        with shadow.open("w",encoding="utf-8",newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=names)
            writer.writeheader()
            writer.writerows(rows)
        with shadow.open(encoding="utf-8",newline="") as stream:
            source_rows=list(csv.DictReader(stream))
        adapter=ArchivedTrade()
        report=check(adapter,shadow,work/"shadow-run")
        if report["status"]!="completed" or adapter.fetches!=1:
            raise AssertionError(report)
        output,=list((work/"shadow-run"/"out").glob("*.csv"))
        with output.open(encoding="utf-8",newline="") as stream:
            result_rows=list(csv.DictReader(stream))
        allowed={(CODE, PERIOD),(CODE,"filled"),(CODE,"filled_pct")}
        differences={(u["code"],k) for u,v in zip(source_rows,result_rows,strict=True) for k in u if u[k]!=v[k]}
        new,=[r for r in result_rows if r["code"]==CODE]
        if not differences <= allowed or (CODE, PERIOD) not in differences or Decimal(new[PERIOD])!=value or new["confirmed"]!=row["confirmed"]:
            raise AssertionError("unexpected shadow delta")
    if canon.read_bytes()!=before:
        raise AssertionError("canonical bytes modified")
    print(json.dumps({"historical_mirror":str(value),"period":PERIOD,"original_duplicate":"blocked",
                      "shadow_output":"verified","canonical_unchanged":True,"new_canonical_cells":0}))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("raw","metadata","canon"): p.add_argument(name,type=Path)
    a=p.parse_args()
    main(a.raw,a.metadata,a.canon)
