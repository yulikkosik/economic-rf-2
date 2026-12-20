from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import tempfile
from pathlib import Path
from ledger_fixture import open_db
from budget_shadow import reserve, BUDGET_SCHEMA

with tempfile.TemporaryDirectory() as tmp:
    db_path=Path(tmp)/"test.sqlite"
    with closing(open_db(db_path)) as db:
        db.executescript(BUDGET_SCHEMA)
        db.execute("INSERT INTO budget VALUES ('p','ENGIE-WAKE','w',1,0,100)")
    def call(i=0, *, lane="ENGIE-WAKE", now=99, window="w"):
        return reserve(db_path,policy="p",lane=lane,window_id=window,trigger_id="t",
          utc_slot=str(i),invocation_id="id-"+str(i),now_ms=now)
    assert call(lane="DOT-WAKE")=="scope_hold"
    assert call(now=100)=="capacity_hold"
    assert call(window="unknown")=="capacity_hold"
    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses=list(pool.map(call,range(8)))
    assert statuses.count("reserved_shadow_only")==1 and statuses.count("capacity_hold")==7
    i=statuses.index("reserved_shadow_only")
    assert call(i)=="already_reserved"
    with closing(open_db(db_path)) as db:
        assert db.execute("SELECT used FROM budget").fetchone()==(1,)
        assert db.execute("SELECT count(*) FROM reservation").fetchone()==(1,)
    print("Eight distinct occurrences cannot overrun one synthetic capacity grant; no sends.")
