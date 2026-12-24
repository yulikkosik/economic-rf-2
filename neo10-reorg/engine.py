"""NEO10 source-only orchestration kernel. No live adapter or deployment.

A deployment must provide a trusted, authenticated, bounded adapter (see Adapter)
and schedule tick on an independent 600-second timer; advance is a separate
worker. SQLite is the isolated reference store, not the existing Neon schema.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Mapping, Protocol, Any

AGENTS = ("Енжі2", "Дот2", "Енжі", "Доті", "Copilot", "Gemini")
SELF = "Нео10"
STATES = {"HEALTHY", "STOPPED", "ERROR", "UNKNOWN"}
OUTCOMES = {"DONE", "ACCEPTED", "STARTED", "NO_EFFECT", "UNKNOWN", "PENDING"}
UNRESOLVED = ("CLAIMED", "SENDING", "ACCEPTED", "STARTED", "UNKNOWN", "PENDING")
TERMINAL = ("DONE", "NO_EFFECT", "DENIED", "SUPERSEDED")
DIAG_FIELDS = {"journals", "errors", "processes", "last_successful", "configuration", "resources"}
EFFECTS = {"DISPATCH", "SELF_REPAIR", "RESTART"}
LEASE = 120
ADVICE_WAIT = 180
MAX_PARALLEL = 6

class RuleMismatch(RuntimeError): pass


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)


def digest(obj: Any) -> str:
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def nonempty(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


class Registry:
    """expected_sha/version must come from an independently approved deployment pin."""
    def __init__(self, path, expected_sha: str, version: str):
        self.path = Path(path)
        self.expected_sha = expected_sha
        self.version = version
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha) or not nonempty(version):
            raise ValueError("invalid trusted pin")

    def check(self) -> dict:
        try:
            raw = self.path.read_bytes()
            actual = hashlib.sha256(raw).hexdigest()
            if actual != self.expected_sha:
                raise RuleMismatch("rule bytes differ from trusted SHA-256")
            text = raw.decode("utf-8")
            matches = list(re.finditer(r"(?m)^Правило №(\d+)\. .+$", text))
            if [int(m.group(1)) for m in matches] != list(range(1, 16)):
                raise RuleMismatch("missing, reordered or duplicate rule headings")
            rule4 = text[matches[3].start():matches[4].start()]
            prompt = re.search(r"«([^»]+)»", rule4)
            if not prompt:
                raise RuleMismatch("missing exact rule 4 prompt")
            return {"version": self.version, "sha256": actual, "prompt": prompt.group(1)}
        except (OSError, UnicodeError) as exc:
            raise RuleMismatch("canonical registry unavailable") from exc


class Adapter(Protocol):
    """All calls must return within their own configured deadlines.

    verify MUST authenticate provenance, actual timestamps, principal, scope,
    operation id, and evidence rather than trusting JSON flags. authorize is
    *current* least-privilege authorization, never a recommendation. capacity
    MUST confirm included (not paid) quota and actual reachability. perform
    receives stable operation IDs for provider deduplication. lookup is read-only:
    NO_EFFECT means authoritative proof of no active and no possible in-flight
    execution. For effectful operations the provider must also fence future or late
    sends of this ID (data.fenced=true, authenticated by verify); absent ACK or expired lease is NEVER NO_EFFECT. The adapter must
    sanitize all diagnostics before returning, and implement secure idempotency
    on the provider side as well. No live adapter is supplied here.
    """
    def observe(self, slot: int, now: int) -> Mapping: ...
    def verify(self, kind: str, evidence: Mapping) -> bool: ...
    def capacity(self, agent: str, kind: str, now: int) -> Mapping: ...
    def authorize(self, op: Mapping) -> bool: ...
    def perform(self, op: Mapping) -> Mapping: ...
    def lookup(self, op: Mapping) -> Mapping: ...
    def safe_procedures(self, diagnostics: Mapping) -> Mapping: ...


class Store:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("durable file required")
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        os.chmod(self.path, 0o600)
        with self.connect() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript("""
                CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS cycles(slot INTEGER PRIMARY KEY, observed_at INTEGER,
                    status TEXT NOT NULL, rule_status TEXT NOT NULL, evidence TEXT, incident TEXT);
                CREATE TABLE IF NOT EXISTS incidents(id TEXT PRIMARY KEY, opened INTEGER NOT NULL,
                    last_slot INTEGER NOT NULL, state TEXT NOT NULL, health TEXT NOT NULL,
                    plan TEXT, plan_round INTEGER, recovered INTEGER);
                CREATE UNIQUE INDEX IF NOT EXISTS single_open_incident
                    ON incidents(state) WHERE state='OPEN';
                CREATE TABLE IF NOT EXISTS operations(id TEXT PRIMARY KEY, incident TEXT,
                    round INTEGER NOT NULL, kind TEXT NOT NULL, logical TEXT NOT NULL,
                    attempt INTEGER NOT NULL, agent TEXT, payload TEXT NOT NULL, status TEXT NOT NULL,
                    claimed INTEGER, checked INTEGER, result TEXT, claim_token TEXT);
                CREATE INDEX IF NOT EXISTS ops_scan ON operations(status,kind,round);
                CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    at INTEGER NOT NULL, kind TEXT NOT NULL, object_id TEXT NOT NULL, data TEXT NOT NULL);
            """)
            if "claim_token" not in {r[1] for r in c.execute("PRAGMA table_info(operations)")}:
                c.execute("ALTER TABLE operations ADD COLUMN claim_token TEXT")

    def connect(self):
        c = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=5000")
        return c

    @contextmanager
    def tx(self):
        c = self.connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def rows(self, sql, args=()):
        with self.connect() as c:
            return [dict(r) for r in c.execute(sql, args)]

    @staticmethod
    def event(c, now, kind, object_id, data):
        c.execute("INSERT INTO events(at,kind,object_id,data) VALUES(?,?,?,?)",
                  (now, kind, str(object_id), canonical(data)))

    def pin(self, registry: Registry, phase: int):
        pin = canonical({"version": registry.version, "sha256": registry.expected_sha, "phase":phase})
        with self.tx() as c:
            c.execute("INSERT OR IGNORE INTO meta VALUES('rules_pin',?)", (pin,))
            if c.execute("SELECT value FROM meta WHERE key='rules_pin'").fetchone()[0] != pin:
                raise RuleMismatch("store belongs to another approved rule version")


def op_view(r):
    return {**dict(r), "payload": json.loads(r["payload"]),
            "result": json.loads(r["result"]) if r["result"] else None}


def validate_plan(data):
    """Reject ambiguous or arbitrary executable proposals. The adapter still
    checks every exact scope and action independently before any effect."""
    tasks = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 50:
        raise ValueError("task set missing or unbounded")
    allowed = {"id", "action", "scope", "instructions", "executor", "alternatives",
               "dependencies", "expected_result", "verification"}
    result, seen, effects = [], set(), set()
    for t in tasks:
        if not isinstance(t, dict) or set(t) != allowed:
            raise ValueError("task fields differ from typed schema")
        if not all(nonempty(t[k]) for k in ("id", "action", "scope", "instructions",
                                             "expected_result", "verification")):
            raise ValueError("empty task fields")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", t["id"]):
            raise ValueError("invalid task id")
        if t["executor"] not in (*AGENTS, SELF):
            raise ValueError("unknown executor")
        if not isinstance(t["alternatives"], list) or not all(a in AGENTS for a in t["alternatives"]):
            raise ValueError("unverified alternative executor")
        if t["executor"] == SELF and t["alternatives"]:
            raise ValueError("self procedure cannot be delegated implicitly")
        if len(set(t["alternatives"])) != len(t["alternatives"]) or t["executor"] in t["alternatives"]:
            raise ValueError("duplicate alternatives")
        if not isinstance(t["dependencies"], list) or not all(nonempty(x) for x in t["dependencies"]):
            raise ValueError("invalid dependencies")
        if len(set(t["dependencies"])) != len(t["dependencies"]):
            raise ValueError("duplicate dependencies")
        effect_key = (t["action"], t["scope"])
        if t["id"] in seen or effect_key in effects:
            raise ValueError("duplicate task or effect scope")
        seen.add(t["id"]); effects.add(effect_key)
        result.append({**t, "dependencies": sorted(t["dependencies"])})
    graph = {t["id"]: set(t["dependencies"]) for t in result}
    if any(not x <= seen for x in graph.values()):
        raise ValueError("missing dependency")
    while graph:
        ready = {k for k,v in graph.items() if not v}
        if not ready:
            raise ValueError("cyclic dependency")
        graph = {k:v-ready for k,v in graph.items() if k not in ready}
    return sorted(result, key=lambda t:t["id"])


class Engine:
    def __init__(self, store: Store, registry: Registry, adapter: Adapter, phase: int = 300):
        if type(phase) is not int or not 0 <= phase < 600:
            raise ValueError("invalid pinned control phase")
        self.store, self.registry, self.adapter, self.phase = store, registry, adapter, phase
        # A mismatched persisted pin is a HOLD, not a reason to stop health observations.
        try:
            self.store.pin(registry,self.phase)
        except RuleMismatch:
            pass

    def _check(self):
        result = self.registry.check()
        self.store.pin(self.registry,self.phase)
        return result

    def _safe_verify(self, kind, evidence):
        try:
            return isinstance(evidence, Mapping) and bool(self.adapter.verify(kind, evidence))
        except Exception:
            return False

    @staticmethod
    def _enqueue(c, now, incident, round_, kind, logical, payload=None, agent=None, attempt=1):
        op_id = digest([incident, round_, kind, logical, attempt])
        n = c.execute("""INSERT OR IGNORE INTO operations
                      (id,incident,round,kind,logical,attempt,agent,payload,status)
                      VALUES(?,?,?,?,?,?,?,?, 'QUEUED')""",
                      (op_id, incident, round_, kind, logical, attempt, agent, canonical(payload or {}))).rowcount
        if n:
            Store.event(c, now, "QUEUED", op_id, {"kind":kind,"payload":payload or {},"agent":agent})
        return op_id

    def tick(self, slot: int, now: int | None = None):
        """Observes slot independently. A stale/invalid registry permits only
        a non-effecting health observation for safety, never a work command."""
        now = slot if now is None else now
        if type(slot) is not int or type(now) is not int or slot % 600 != self.phase or not slot <= now < slot + 600:
            raise ValueError("slot must be actual UTC 10-minute slot")
        try:
            self._check()
            rules = "VERIFIED"
        except RuleMismatch:
            rules = "HOLD_RULES"
        with self.store.tx() as c:
            # Record provably abandoned earlier slots; an interrupted read-only
            # probe never prevents the next fresh scheduled cycle.
            for old in c.execute("SELECT slot FROM cycles WHERE status='PROBING' AND slot<?",(slot,)).fetchall():
                c.execute("UPDATE cycles SET status='INTERRUPTED' WHERE slot=? AND status='PROBING'",(old["slot"],))
                Store.event(c,now,"PROBE_INTERRUPTED",old["slot"],{})
            if not c.execute("INSERT OR IGNORE INTO cycles(slot,status,rule_status) VALUES(?,'PROBING',?)",
                             (slot,rules)).rowcount:
                return {"duplicate":True,"slot":slot}
            Store.event(c, now, "PROBE_BEGIN", slot, {"rule_status":rules})
        try:
            ev = dict(self.adapter.observe(slot,now))
            valid = (ev.get("status") in STATES and nonempty(ev.get("ref"))
                     and type(ev.get("observed_at")) is int and slot <= ev["observed_at"] < slot+600
                     and ev["observed_at"] <= now+30 and self._safe_verify("HEALTH",ev))
            if not valid:
                ev = {"status":"UNKNOWN","reason":"UNVERIFIED_OBSERVATION","observed_at":now}
        except Exception:
            ev = {"status":"UNKNOWN","reason":"OBSERVE_ERROR","observed_at":now}
        # Check pin again before any new operational commands are queued.
        try:
            self._check()
        except RuleMismatch:
            rules = "HOLD_RULES"
        with self.store.tx() as c:
            current=c.execute("SELECT status FROM cycles WHERE slot=?",(slot,)).fetchone()
            if current["status"]!="PROBING":
                Store.event(c,now,"LATE_PROBE_IGNORED",slot,{})
                return {"slot":slot,"rule_status":rules,"late":True}
            incident = c.execute("SELECT * FROM incidents WHERE state='OPEN'").fetchone()
            iid = incident["id"] if incident else None
            if rules == "VERIFIED" and ev["status"] != "HEALTHY":
                if iid is None:
                    iid = digest(["incident", slot])
                    c.execute("INSERT INTO incidents(id,opened,last_slot,state,health) VALUES(?,?,?,'OPEN',?)",
                              (iid,slot,slot,canonical(ev)))
                    Store.event(c,now,"INCIDENT_OPENED",iid,ev)
                elif slot >= incident["last_slot"]:
                    c.execute("UPDATE incidents SET last_slot=?,health=? WHERE id=?",
                              (slot,canonical(ev),iid))
                self._enqueue(c,now,iid,slot,"DIAGNOSE","diagnose",{"health":ev},SELF)
            elif iid is not None and slot >= incident["last_slot"]:
                c.execute("UPDATE incidents SET last_slot=?,health=? WHERE id=?",
                          (slot,canonical(ev),iid))
            c.execute("UPDATE cycles SET status=?,rule_status=?,observed_at=?,evidence=?,incident=? WHERE slot=?",
                      (ev["status"],rules,ev["observed_at"],canonical(ev),iid,slot))
            Store.event(c,now,"PROBE_RESULT",slot,{"evidence":ev,"rule_status":rules,"incident":iid})
            if rules == "VERIFIED":
                self._enqueue(c,now,iid,slot,"INDEPENDENT_CHECK","independent",
                              {"health":ev,"slot":slot,"exclude":[SELF]})
        return {"slot":slot,"rule_status":rules,"evidence":ev,"incident":iid}

    def _capacity(self, agent, kind, now):
        if agent == SELF:
            return True
        try:
            cap = dict(self.adapter.capacity(agent,kind,now))
            return (cap.get("agent") == agent and cap.get("available") is True and
                    cap.get("included") is True and nonempty(cap.get("ref")) and
                    self._safe_verify("CAPACITY",cap))
        except Exception:
            return False

    def _agents(self, op):
        payload = op["payload"]
        if op["agent"] is not None:
            choices = [op["agent"]]
        else:
            choices = payload.get("candidates", list(AGENTS))
        return [a for a in choices if a not in payload.get("exclude",[])]

    def _claim(self, op, now):
        selected = next((a for a in self._agents(op) if self._capacity(a,op["kind"],now)),None)
        if selected is None:
            return None
        try:
            self._check()
        except RuleMismatch:
            return None
        with self.store.tx() as c:
            if not self._effect_current(c,op):
                return None
            token=uuid.uuid4().hex
            n = c.execute("UPDATE operations SET status='CLAIMED',agent=?,claimed=?,claim_token=? WHERE id=? AND status='QUEUED'",
                          (selected,now,token,op["id"])).rowcount
            if not n:
                return None
            Store.event(c,now,"CLAIMED",op["id"],{"agent":selected})
            return op_view(c.execute("SELECT * FROM operations WHERE id=?",(op["id"],)).fetchone())

    @staticmethod
    def _effect_current(c, op):
        if op["kind"] not in EFFECTS:
            return True
        inc = c.execute("SELECT * FROM incidents WHERE id=? AND state='OPEN'",(op["incident"],)).fetchone()
        if not inc or not inc["plan"] or inc["plan_round"] != op["round"]:
            return False
        if op["kind"] != "RESTART" and json.loads(inc["health"])["status"] not in ("STOPPED","ERROR"):
            return False
        if op["kind"] == "RESTART":
            # No other effect can be unknown or active during a restart.
            if c.execute("""SELECT 1 FROM operations WHERE incident=? AND id<>?
                            AND kind IN ('DISPATCH','SELF_REPAIR','RESTART')
                            AND status NOT IN ('DONE','NO_EFFECT','DENIED','SUPERSEDED') LIMIT 1""",
                         (op["incident"],op["id"])).fetchone():
                return False
        return True

    def _outcome(self, op, answer, now):
        try:
            answer = dict(answer)
            valid = (answer.get("operation_id") == op["id"] and answer.get("status") in OUTCOMES
                     and nonempty(answer.get("ref")) and isinstance(answer.get("data"),dict)
                     and self._safe_verify("OUTCOME",answer))
            if valid and answer["status"] == "NO_EFFECT":
                valid = (answer["data"].get("no_effect") is True and answer["data"].get("no_active") is True
                         and (op["kind"] not in EFFECTS or answer["data"].get("fenced") is True))
            if not valid:
                raise ValueError
        except Exception:
            answer = {"operation_id":op["id"],"status":"UNKNOWN","data":{"reason":"UNVERIFIED_OUTCOME"}}
        with self.store.tx() as c:
            current=c.execute("SELECT status,claim_token FROM operations WHERE id=?",(op["id"],)).fetchone()
            old=current["status"]
            if current["claim_token"] != op["claim_token"]:
                Store.event(c,now,"STALE_CLAIM_OUTCOME_IGNORED",op["id"],{})
                return
            if old in TERMINAL:
                Store.event(c,now,"LATE_OUTCOME_IGNORED",op["id"],{"status":answer["status"],"old":old})
                return
            # A stale completion cannot regress a stronger observed state.
            new = answer["status"]
            if old == "STARTED" and new in ("ACCEPTED","PENDING"):
                new = old
            c.execute("UPDATE operations SET status=?,checked=?,result=? WHERE id=?",
                      (new,now,canonical(answer),op["id"]))
            Store.event(c,now,"OUTCOME",op["id"],answer)

    def _do(self, op, now):
        try:
            self._check()
        except RuleMismatch:
            # No provider call was made; keep the operation durably quarantined.
            self._deny(op,now,"RULE_PIN_MISMATCH")
            return
        try:
            allowed = self.adapter.authorize(op) is True
        except Exception:
            allowed = False
        if not allowed:
            self._deny(op,now,"AUTHORIZATION_NOT_CONFIRMED")
            return
        try:
            self._check()
        except RuleMismatch:
            self._deny(op,now,"RULE_PIN_MISMATCH")
            return
        # CLAIMED is only pre-send. A lease expiry can close it before the send
        # CAS. SENDING is never replayed; only fenced provider evidence closes it.
        with self.store.tx() as c:
            if not self._effect_current(c,op):
                c.execute("UPDATE operations SET status='QUEUED',claimed=NULL WHERE id=? AND status='CLAIMED' AND claim_token=?",(op["id"],op["claim_token"]))
                Store.event(c,now,"STALE_EFFECT_HELD",op["id"],{})
                return
            if not c.execute("UPDATE operations SET status='SENDING' WHERE id=? AND status='CLAIMED' AND claim_token=?",(op["id"],op["claim_token"])).rowcount:
                return
            Store.event(c,now,"SENDING",op["id"],{})
        try:
            outcome = self.adapter.perform(op)
        except Exception:
            outcome = None  # external effect may have happened; never replay
        self._outcome(op,outcome,now)

    def _deny(self, op, now, reason):
        with self.store.tx() as c:
            if c.execute("UPDATE operations SET status='DENIED',checked=? WHERE id=? AND status='CLAIMED' AND claim_token=?",
                         (now,op["id"],op["claim_token"])).rowcount:
                Store.event(c,now,"DENIED",op["id"],{"reason":reason})

    def _reconcile(self, op, now):
        try:
            self._check()
            if op["status"]=="CLAIMED":
                # CAS prevents a delayed claimant from ever reaching SENDING.
                with self.store.tx() as c:
                    if c.execute("UPDATE operations SET status='QUEUED',claimed=NULL WHERE id=? AND status='CLAIMED' AND claim_token=?",(op["id"],op["claim_token"])).rowcount:
                        Store.event(c,now,"EXPIRED_PRESEND_RELEASED",op["id"],{})
                return
            self._outcome(op,self.adapter.lookup(op),now)
        except RuleMismatch:
            return
        except Exception:
            self._outcome(op,None,now)

    @staticmethod
    def _verified_task(op, dispatched):
        if not op or op["status"] != "DONE" or not dispatched:
            return False
        data = (op["result"] or {}).get("data",{})
        return (data.get("verified") is True and data.get("target_operation_id") == dispatched["id"]
                and nonempty(data.get("technical_ref")) and op["agent"] != dispatched["agent"])

    def _safe_candidates(self):
        # External/local policy lookup is outside every durable write transaction;
        # the health executor stays independent even if the worker is stalled.
        rows=self.store.rows("""SELECT o.* FROM operations o JOIN incidents i ON i.id=o.incident
                              WHERE i.state='OPEN' AND i.plan IS NULL AND o.kind='DIAGNOSE'
                              AND o.status='DONE' ORDER BY o.round DESC""")
        for row in rows:
            op=op_view(row)
            diagnostics=(op["result"] or {}).get("data",{})
            if not DIAG_FIELDS <= set(diagnostics):
                continue
            try:
                raw=dict(self.adapter.safe_procedures(diagnostics))
                ts=validate_plan(raw)
                if self._safe_verify("SAFE_PROCEDURES", raw) and all(t["executor"]==SELF for t in ts):
                    return (op["id"], ts)
            except Exception:
                pass
            break
        return None

    def _schedule(self, now, rules, safe_candidates=None):
        """Schedule from authenticated durable results only; never execute an LLM message."""
        with self.store.tx() as c:
            inc = c.execute("SELECT * FROM incidents WHERE state='OPEN'").fetchone()
            if not inc:
                return
            iid = inc["id"]
            ops = [op_view(r) for r in c.execute("SELECT * FROM operations WHERE incident=? ORDER BY round,attempt,id",(iid,))]
            def get(kind, round_=None, logical=None):
                return [o for o in ops if o["kind"]==kind and (round_ is None or o["round"]==round_)
                        and (logical is None or o["logical"]==logical)]
            def put(kind,round_,logical,payload=None,agent=None,attempt=1):
                return self._enqueue(c,now,iid,round_,kind,logical,payload,agent,attempt)
            diagnoses = [o for o in get("DIAGNOSE") if o["status"]=="DONE"
                         and DIAG_FIELDS <= set((o["result"] or {}).get("data",{}))]
            if not diagnoses:
                return
            diag = diagnoses[-1]
            dr = diag["round"]
            diagnostics = diag["result"]["data"]
            # No duplicate outstanding advisory inquiry to the same named agent.
            for agent in AGENTS:
                if not any(o["agent"]==agent and o["status"] not in TERMINAL
                           for o in get("RECOMMEND")):
                    put("RECOMMEND",dr,agent,{"prompt":rules["prompt"],"diagnostics":diagnostics,
                                               "diagnostic_op":diag["id"]},agent)
            health = json.loads(inc["health"])
            # A genuinely new diagnostic may supersede a definitively rejected
            # plan, never an in-flight or unknown effect. A denied action is not
            # a signal to try another route.
            if inc["plan"] is not None and dr > inc["plan_round"] and health["status"] in ("STOPPED","ERROR"):
                prior_round=inc["plan_round"]
                prior_plan=json.loads(inc["plan"])["tasks"]
                old_review=get("PLAN_REVIEW",prior_round)
                review_rejected=False
                if old_review and old_review[-1]["status"]=="DONE":
                    rr=(old_review[-1]["result"] or {}).get("data",{})
                    review_rejected=(rr.get("approved") is False and rr.get("plan_digest")==digest(prior_plan)
                                     and nonempty(rr.get("technical_ref")))
                old_effects=[o for o in ops if o["round"]==prior_round and o["kind"] in EFFECTS]
                active=any(o["status"] in UNRESOLVED for o in old_effects)
                denial=any(o["status"]=="DENIED" for o in old_effects)
                independently_failed=False
                for v in get("VERIFY_TASK",prior_round):
                    ev=(v["result"] or {}).get("data",{})
                    if v["status"]=="DONE" and ev.get("verified") is False and nonempty(ev.get("technical_ref")):
                        target=next((o for o in old_effects if o["id"]==ev.get("target_operation_id")),None)
                        independently_failed |= bool(target and v["agent"]!=target["agent"] and target["status"]=="DONE")
                exhausted=False
                for t in prior_plan:
                    ta=[o for o in old_effects if o["logical"]==t["id"] and o["kind"] in ("DISPATCH","SELF_REPAIR")]
                    if ta and all(o["status"]=="NO_EFFECT" for o in ta):
                        exhausted |= set([t["executor"],*t["alternatives"]]) <= {o["agent"] for o in ta}
                if not active and not denial and (review_rejected or independently_failed or exhausted):
                    # Atomically fence not-yet-started operations from superseded plan.
                    c.execute("""UPDATE operations SET status='SUPERSEDED' WHERE incident=? AND round=?
                                 AND kind IN ('PLAN_REVIEW','DISPATCH','SELF_REPAIR','VERIFY_TASK','RESTART','VERIFY_RECOVERY')
                                 AND status='QUEUED'""",(iid,prior_round))
                    c.execute("UPDATE incidents SET plan=NULL,plan_round=NULL WHERE id=?",(iid,))
                    Store.event(c,now,"PLAN_SUPERSEDED",iid,{"old_round":prior_round,"fresh_round":dr})
                    return
            if inc["plan"] is None and health["status"] in ("STOPPED","ERROR"):
                # Locally preconfigured safe procedures don't wait for other agents.
                # This is a bounded read-only policy lookup, not a repair call.
                safe = safe_candidates[1] if safe_candidates and safe_candidates[0]==diag["id"] else None
                recs = get("RECOMMEND",dr)
                vals = []
                for r in recs:
                    if r["status"]=="DONE":
                        try: vals.append((r["id"],validate_plan(r["result"]["data"])))
                        except (ValueError,TypeError,KeyError): pass
                ready = now >= dr+ADVICE_WAIT or (len(recs)==len(AGENTS) and all(r["status"] in TERMINAL for r in recs))
                chosen, refs = None, []
                if safe:
                    chosen,refs = safe,[diag["id"]]
                elif ready and vals:
                    distinct = {canonical(v) for _,v in vals}
                    if len(distinct)==1:
                        chosen,refs = vals[0][1],[v[0] for v in vals]
                        # Only preconfigured verified procedures may run as SELF.
                        if any(t["executor"]==SELF for t in chosen):
                            chosen=None
                    else:
                        resolution = get("RESOLVE",dr)
                        if resolution and resolution[-1]["status"]=="DONE":
                            try:
                                result = resolution[-1]["result"]["data"]
                                if set(result.get("proposal_ids",[])) != {v[0] for v in vals} or not nonempty(result.get("rationale")):
                                    raise ValueError
                                chosen = validate_plan(result)
                                if any(t["executor"]==SELF for t in chosen):
                                    raise ValueError
                                refs=[resolution[-1]["id"],*[v[0] for v in vals]]
                            except (ValueError,TypeError,KeyError): chosen=None
                        else:
                            put("RESOLVE",dr,"conflicts",{"proposals":[{"id":i,"tasks":t} for i,t in vals],
                                                           "diagnostics":diagnostics})
                # Do not create another plan for same round after failed recovery.
                prior = get("PLAN_REVIEW",dr)
                if prior and prior[-1]["status"] in TERMINAL:
                    chosen=None
                if chosen:
                    historical={(o["payload"]["task"]["action"],o["payload"]["task"]["scope"])
                                for o in ops if o["kind"] in ("DISPATCH","SELF_REPAIR")
                                and o["status"] in ("DONE","DENIED") and "task" in o["payload"]}
                    if any((t["action"],t["scope"]) in historical for t in chosen):
                        return
                    c.execute("UPDATE incidents SET plan=?,plan_round=? WHERE id=?",
                              (canonical({"tasks":chosen,"refs":refs}),dr,iid))
                    Store.event(c,now,"PLAN_SELECTED",iid,{"round":dr,"tasks":chosen,"refs":refs})
                    # Independent verification of proposed task plan before external task effects.
                    # A policy-selected SELF plan is allowed without waiting: exact allowlist grant
                    # is rechecked when performing; independent technical result is still required.
                    if not all(t["executor"]==SELF for t in chosen):
                        put("PLAN_REVIEW",dr,"plan",{"tasks":chosen,"refs":refs,"exclude":[t["executor"] for t in chosen]})
                    return
            if not inc["plan"]:
                return
            plan = json.loads(inc["plan"]); pr = inc["plan_round"]; tasks = plan["tasks"]
            local = all(t["executor"]==SELF for t in tasks)
            review = get("PLAN_REVIEW",pr)
            if not local:
                if not review:
                    put("PLAN_REVIEW",pr,"plan",{"tasks":tasks,"refs":plan["refs"],"exclude":[t["executor"] for t in tasks]})
                    return
                verified_plan = review[-1]
                review_data = (verified_plan["result"] or {}).get("data",{})
                if (verified_plan["status"]!="DONE" or review_data.get("approved") is not True
                    or review_data.get("plan_digest") != digest(tasks)
                    or not nonempty(review_data.get("technical_ref"))):
                    return
            # Only confirmed outage starts new repair effects. Already started tasks reconcile,
            # and completed repairs can be independently checked, even if health changes.
            permit_new = health["status"] in ("STOPPED","ERROR")
            verified = set()
            for t in tasks:
                tid=t["id"]
                attempts = get("SELF_REPAIR" if t["executor"]==SELF else "DISPATCH",pr,tid)
                completed = next((a for a in reversed(attempts) if a["status"]=="DONE"),None)
                checks=get("VERIFY_TASK",pr,tid)
                if completed and checks and self._verified_task(checks[-1],completed):
                    verified.add(tid)
                elif completed and not checks:
                    put("VERIFY_TASK",pr,tid,{"task":t,"target_operation_id":completed["id"],
                                              "technical_result":completed["result"],"exclude":[completed["agent"],SELF]})
            for t in tasks:
                tid=t["id"]
                if not permit_new or tid in verified or not set(t["dependencies"]) <= verified:
                    continue
                kind="SELF_REPAIR" if t["executor"]==SELF else "DISPATCH"
                attempts=get(kind,pr,tid)
                if any(o["status"] not in ("NO_EFFECT","DENIED") for o in attempts):
                    continue
                # DENIED is an authority refusal, not permission to seek another route.
                if any(o["status"]=="DENIED" for o in attempts):
                    continue
                tried={o["agent"] for o in attempts}
                choices=[a for a in [t["executor"],*t["alternatives"]] if a not in tried]
                if choices:
                    put(kind,pr,tid,{"task":t,"candidates":choices,"plan_digest":digest(tasks)},
                        SELF if kind=="SELF_REPAIR" else None,attempt=len(attempts)+1)
            if len(verified)!=len(tasks):
                return
            restart=get("RESTART",pr)
            if not restart:
                put("RESTART",pr,"restart",{"plan_digest":digest(tasks),"verified_tasks":sorted(verified),
                                              "incident":iid},SELF)
                return
            r=restart[-1]
            if r["status"]!="DONE":
                return
            data=(r["result"] or {}).get("data",{})
            if data.get("restarted") is not True or not nonempty(data.get("restart_ref")):
                return
            verification=get("VERIFY_RECOVERY",pr)
            if not verification:
                put("VERIFY_RECOVERY",pr,"recovery",{"restart_op":r["id"],"restart_evidence":data,"exclude":[SELF]})
            elif verification[-1]["status"]=="DONE":
                ev=(verification[-1]["result"] or {}).get("data",{})
                # Both direct post-restart and independent health evidence needed.
                direct=c.execute("""SELECT * FROM cycles WHERE incident=? AND status='HEALTHY'
                                  AND observed_at>? AND rule_status='VERIFIED' ORDER BY slot DESC LIMIT 1""",
                                 (iid,r["checked"] or now)).fetchone()
                if (direct and ev.get("healthy") is True and ev.get("restart_op")==r["id"]
                    and nonempty(ev.get("technical_ref"))):
                    c.execute("UPDATE incidents SET state='RECOVERED',recovered=? WHERE id=? AND state='OPEN'",(now,iid))
                    Store.event(c,now,"RECOVERY_VERIFIED",iid,
                                {"restart":r["id"],"verification":verification[-1]["id"],"cycle":direct["slot"]})

    def advance(self, now: int, max_ops: int = 24):
        """Bounded separate worker step. Unresolved effects are looked up only.
        Independent queued operations run in parallel, never across unmet dependencies."""
        if type(now) is not int or not 1 <= max_ops <= 100:
            raise ValueError("invalid worker bounds")
        try:
            rules=self._check()
        except RuleMismatch:
            with self.store.tx() as c:
                Store.event(c,now,"HOLD_RULES","worker",{})
            return {"rule_status":"HOLD_RULES","processed":0}
        def scan_unresolved():
            placeholders=",".join("?" for _ in UNRESOLVED)
            return [op_view(r) for r in self.store.rows(
                f"SELECT * FROM operations WHERE status IN ({placeholders}) "
                "AND COALESCE(checked,claimed,0)<=? ORDER BY COALESCE(checked,claimed,0),id LIMIT ?",
                (*UNRESOLVED,now-LEASE,max_ops//2))]
        pending=scan_unresolved()
        if pending:
            with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as pool:
                list(pool.map(lambda op:self._reconcile(op,now),pending))
        processed=len(pending)
        # Allow successive dependency levels in one worker invocation, subject to bound.
        for _ in range(max_ops):
            try:
                rules=self._check()
            except RuleMismatch:
                break
            before=self.store.rows("SELECT COALESCE(MAX(seq),0) AS seq FROM events")[0]["seq"]
            self._schedule(now,rules,self._safe_candidates())
            after=self.store.rows("SELECT COALESCE(MAX(seq),0) AS seq FROM events")[0]["seq"]
            if processed>=max_ops:
                break
            queued=[op_view(r) for r in self.store.rows(
                """SELECT * FROM operations WHERE status='QUEUED'
                   ORDER BY CASE kind WHEN 'DIAGNOSE' THEN 0 WHEN 'INDEPENDENT_CHECK' THEN 1
                   WHEN 'VERIFY_TASK' THEN 2 WHEN 'RESTART' THEN 3 WHEN 'VERIFY_RECOVERY' THEN 4
                   WHEN 'SELF_REPAIR' THEN 5 ELSE 6 END,round,id""")]
            claimed=[]
            for op in queued:
                if len(claimed)>=min(MAX_PARALLEL,max_ops-processed):
                    break
                row=self._claim(op,now)
                if row: claimed.append(row)
            if not claimed:
                # Plan selection/supersession is durable progress even when
                # every agent is unavailable. Continue to schedule local work.
                if after > before:
                    continue
                break
            with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as pool:
                list(pool.map(lambda op:self._do(op,now),claimed))
            processed+=len(claimed)
        return {"rule_status":"VERIFIED","processed":processed}
