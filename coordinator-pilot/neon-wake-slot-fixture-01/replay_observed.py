"""Replay observed slot filtering with synthetic admission; no network or sends."""
import json
from datetime import datetime
from pathlib import Path
from check_marker_lanes import classify_lane

HERE = Path(__file__).resolve().parent
E, D = "ENGIE-WAKE", "DOT-WAKE"

def at(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

def fixture_slot(stamp):
    # Only for archival display: never authenticate a request by rounding.
    t = at(stamp)
    return {"schedule_id": "engiewake63-archive",
            "scheduled_at": t.replace(minute=t.minute//10*10,second=0,microsecond=0)
            .isoformat(timespec="milliseconds").replace("+00:00", "Z")}

def main():
    archive = json.loads((HERE/"observed_20261220.json").read_text())
    events = sorted(archive["logs"], key=lambda r: at(r["time"]))
    rows = archive["comments"]
    assert len(events) == 4 and len(rows) == 6
    for pos in (1, 3):
        duplicate, prev_sent = events[pos], events[pos-1]
        assert duplicate["outcome"] == "WAKE63 duplicate"
        bounds = at(prev_sent["time"]), at(duplicate["time"])
        previous = max((r for r in rows if at(r["time"]) <= bounds[1]),key=lambda r: at(r["time"]))
        assert previous["kind"] == D  # correlation, not proof of deployed algorithm
        assert 0 < (bounds[1] - bounds[0]).total_seconds() < 600  # second hypothesis fits too
        a,b=fixture_slot(prev_sent["time"]),fixture_slot(duplicate["time"])
        assert a != b
        claim={"kind":E,"occurrence":b}
        history=[{"kind":E,"occurrence":a,"state":"sent"},
                 {"kind":D,"occurrence":fixture_slot(previous["time"]),"state":"sent"}]
        assert classify_lane(E,b,claim,"allowed",history) == "distinct_slot_fixture_only"
        assert classify_lane(E,b,claim,"unknown",history) == "unknown_rate_hold"
        assert classify_lane(E,b,None,"allowed",history) == "unknown_proof_hold"
        print(b["scheduled_at"]+": distinct in candidate; live policy/source unknown")
    print("Two observed skips replayed. Two old-rule hypotheses fit; neither established.")
if __name__ == "__main__":
    main()
