from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
from ledger_fixture import SCHEMA, claim, open_db

with tempfile.TemporaryDirectory() as d:
    path=Path(d)/"ledger.sqlite"
    with closing(open_db(path)) as db:
        db.executescript(SCHEMA)
    first=datetime(2026,12,20,22,10,tzinfo=timezone.utc)
    at=lambda i: (first+timedelta(minutes=10*i)).isoformat()
    call=lambda i=0, key="event-0", auth=True, rate="allowed": claim(path,"T",at(i),key,auth,rate)
    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes=list(pool.map(lambda _:call(),range(8)))
    assert outcomes.count("recorded_fixture_only")==1 and outcomes.count("already_claimed")==7
    assert call(i=1)=="registry_conflict"
    assert call(key="mismatch")=="registry_conflict"
    assert call(i=1,key="event-1",auth=False)=="unverified"
    assert call(i=1,key="event-1",rate="unknown")=="capacity_hold"
    with closing(open_db(path)) as db:
        db.execute("UPDATE engie_slot SET state='sent',comment_id=9001")
    for i in range(1,433):
        assert call(i=i,key=f"event-{i}")=="recorded_fixture_only"
    assert call()=="duplicate"  # confirmed slot is not dropped after 32 newer deliveries
    with closing(open_db(path)) as db:
        db.execute("UPDATE engie_slot SET state='unknown' WHERE invocation_id='event-432'")
    assert call(i=432,key="event-432")=="unknown_hold"
    print("8-way concurrency: 1 claim; retained 432 newer keys; prior sent and unknown held.")
