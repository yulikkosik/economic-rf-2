/** Source-only Neo10 diagnosis adapter for Node.js 24.
 * No live transport, credentials, model calls, SQL writes or operational invocations.
 * The deployment must inject authenticated, genuinely read-only adapters. In particular,
 * authenticate must verify source, scope, observation time, evidence and returned payload
 * at a trust boundary; it must NOT trust a user-supplied `verified: true` flag.
 */
export const SCOPE = Object.freeze({
  projectId: 'weathered-feather-93356107', branchId: 'br-holy-feather-bhc7uq4n',
  databaseName: 'dot2_test', functionSlug: 'dot2coordwake',
  triggerId: 'trigger-4032a964-92b1-49b9-b98d-a51b78f516b8', functionPath: '/check',
});
export const CRON = '5,15,25,35,45,55 * * * *';
const SERVICE = 'neon-function/dot2coordwake';
const CHECK_PREFIX = 'NEO10-CHECK-';
const WORK_PREFIX = 'VNEO-WAVES-';
const WINDOW_MS = 60 * 60 * 1000;
const FRESH_MS = 120 * 1000;
const MAX_ROWS = 20;
const MAX_LOG_ROWS = 240;
const SKEW_MS = 5 * 1000;
const ALIGNED_MS = 90 * 1000;

// Single SELECT snapshot on the exact already-observed schema. The lateral aggregate
// conservatively treats missing, duplicate or mismatching ACK as unresolved; a missing
// receipt is not proof of a stopped process. Fixed parameters are prefix filters only.
export const READ_SNAPSHOT_SQL = `WITH observed AS (
  SELECT statement_timestamp() AS observed_at
), scoped AS (
  SELECT r.run_id, r.scheduled_at, r.started_at, r.status,
         r.github_comment_id::text AS github_comment_id, r.github_created_at,
         a.ack_count, a.match_count, a.acknowledged_at, a.event_id
  FROM public.dot2_coord_wake_receipt r
  CROSS JOIN LATERAL (
    SELECT count(*) AS ack_count,
           count(*) FILTER (WHERE x.comment_id = r.github_comment_id
             AND x.acknowledged_at >= r.started_at AND x.event_id IS NOT NULL
             AND length(x.event_id) > 0) AS match_count,
           max(x.acknowledged_at) AS acknowledged_at, max(x.event_id) AS event_id
    FROM public.dot2_coord_wake_ack x WHERE x.run_id = r.run_id
  ) a
  WHERE r.run_id LIKE $1 OR r.run_id LIKE $2
), inventory AS (
  SELECT *, (status = 'delivered' AND ack_count = 1 AND match_count = 1) AS confirmed_ack
  FROM scoped
)
SELECT (SELECT observed_at FROM observed) AS observed_at,
       (SELECT count(*) FROM inventory WHERE run_id LIKE $1 AND confirmed_ack IS NOT TRUE)::text AS pending_check_count,
       (SELECT count(*) FROM inventory WHERE run_id LIKE $2 AND confirmed_ack IS NOT TRUE)::text AS pending_work_count,
       COALESCE((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.scheduled_at DESC, x.run_id DESC)
         FROM (SELECT * FROM inventory WHERE run_id LIKE $1 ORDER BY scheduled_at DESC, run_id DESC LIMIT 20) x), '[]'::jsonb) AS latest_checks,
       COALESCE((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.scheduled_at DESC, x.run_id DESC)
         FROM (SELECT * FROM inventory WHERE run_id LIKE $2 ORDER BY scheduled_at DESC, run_id DESC LIMIT 20) x), '[]'::jsonb) AS latest_work,
       COALESCE((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.scheduled_at DESC, x.run_id DESC)
         FROM (SELECT * FROM inventory WHERE run_id LIKE $1 AND confirmed_ack IS NOT TRUE ORDER BY scheduled_at DESC, run_id DESC LIMIT 20) x), '[]'::jsonb) AS pending_checks,
       COALESCE((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.scheduled_at DESC, x.run_id DESC)
         FROM (SELECT * FROM inventory WHERE run_id LIKE $2 AND confirmed_ack IS NOT TRUE ORDER BY scheduled_at DESC, run_id DESC LIMIT 20) x), '[]'::jsonb) AS pending_work,
       (SELECT to_jsonb(x) FROM (SELECT * FROM inventory WHERE run_id LIKE $1 AND confirmed_ack IS TRUE ORDER BY acknowledged_at DESC LIMIT 1) x) AS last_check_ack,
       (SELECT to_jsonb(x) FROM (SELECT * FROM inventory WHERE run_id LIKE $2 AND confirmed_ack IS TRUE ORDER BY acknowledged_at DESC LIMIT 1) x) AS last_work_ack`;

const own = (o,k) => Object.prototype.hasOwnProperty.call(o, k);
const object = x => x !== null && typeof x === 'object' && !Array.isArray(x);
const id = s => typeof s === 'string' && /^[A-Za-z0-9_.:/-]{1,200}$/.test(s) ? s : null;
function ms(x) { const t = x instanceof Date ? x.getTime() : typeof x === 'string' ? Date.parse(x) : NaN; return Number.isFinite(t) ? t : null; }
const iso = t => t === null ? null : new Date(t).toISOString();
const date = x => iso(ms(x));
const fresh = (t, now) => t !== null && t <= now + SKEW_MS && t >= now - FRESH_MS;
function count(n) {
  if (typeof n === 'string' && /^\d{1,16}$/.test(n)) n=Number(n);
  return Number.isSafeInteger(n) && n >= 0 ? n : null;
}
function sameScope(scope) {
  return object(scope) && Object.keys(SCOPE).every(k => scope[k] === SCOPE[k]);
}
class DiagnosisError extends Error { constructor(code){super(code); this.code=code;} }
const diagError = code => new DiagnosisError(code);
function require(condition, code) { if (!condition) throw diagError(code); }
function timeout(operation, limitMs) {
  const controller = new AbortController();
  let timer;
  return Promise.race([
    Promise.resolve().then(() => operation(controller.signal)),
    new Promise((_, reject) => {timer = setTimeout(() => {controller.abort(); reject(diagError('TIMEOUT'));},limitMs);}),
  ]).finally(() => clearTimeout(timer));
}
function safeFailure(e) {
  return e instanceof DiagnosisError ? e.code : (e?.code === '42501' || e?.status === 401 || e?.status === 403 ? 'ACCESS_DENIED' : 'READ_FAILED');
}
async function take(kind, reader, request, authenticate, now, deadlineMs) {
  if (typeof reader !== 'function') return {state:'UNAVAILABLE', reason:'READER_NOT_CONFIGURED'};
  try {
    return await timeout(async signal => {
      const envelope = await reader({...request, signal});
      require(object(envelope) && sameScope(envelope.scope) && envelope.kind === kind && id(envelope.ref), 'EVIDENCE_SCOPE_OR_REF_MISMATCH');
      require(fresh(ms(envelope.observedAt), now), 'EVIDENCE_STALE_OR_FUTURE');
      require(await authenticate(kind, envelope, {scope:SCOPE, signal}) === true, 'EVIDENCE_AUTHENTICATION_FAILED');
      return {state:'AUTHENTICATED', ref:envelope.ref, observedAt:date(envelope.observedAt), data:envelope.data};
    }, deadlineMs);
  } catch(e) { return {state:'UNAVAILABLE', reason:safeFailure(e)}; }
}
function allowedRun(s,prefix) { return !!id(s) && s.startsWith(prefix); }
function cleanReceipt(r,prefix,now) {
  require(object(r) && allowedRun(r.run_id,prefix), 'RECEIPT_SCOPE_MISMATCH');
  const scheduled=ms(r.scheduled_at), started=ms(r.started_at), ack=ms(r.acknowledged_at), created=ms(r.github_created_at);
  require(scheduled!==null && scheduled<=now+SKEW_MS && (started===null || (started>=scheduled-SKEW_MS && started<=now+SKEW_MS))
    && (ack===null || ack<=now+SKEW_MS) && (created===null || created<=now+SKEW_MS), 'RECEIPT_TIME_INVALID');
  const ackCount=count(r.ack_count), matchCount=count(r.match_count);
  require(ackCount!==null && matchCount!==null && matchCount<=ackCount, 'ACK_COUNTS_INVALID');
  const status=id(r.status);
  const comment=id(r.github_comment_id), event=id(r.event_id);
  const confirmed=status==='delivered' && ackCount===1 && matchCount===1 && started!==null && ack!==null && ack>=started && !!comment && !!event;
  require((r.confirmed_ack===true)===confirmed, 'ACK_PROOF_INCONSISTENT');
  return {runId:r.run_id, scheduledAt:iso(scheduled), startedAt:iso(started), status:status||'UNKNOWN', commentId:comment,
    githubCreatedAt:iso(created), ackAt:iso(ack), ackEventId:event, ackCount, matchCount, ackConfirmed:confirmed,
    receiptState:confirmed?'ACK_CONFIRMED':ackCount===0?'ACK_MISSING':'ACK_MISMATCH_OR_NOT_DELIVERED'};
}
function readReceipts(db, now) {
  if(db.state!=='AUTHENTICATED') return {state:db.state, reason:db.reason};
  try {
    const rows=db.data?.rows;
    require(Array.isArray(rows) && rows.length===1 && object(rows[0]), 'SQL_SNAPSHOT_SHAPE_INVALID');
    const r=rows[0];
    require(fresh(ms(r.observed_at),now), 'SQL_SNAPSHOT_STALE_OR_FUTURE');
    const arrays={};
    for(const [name,prefix] of [['latest_checks',CHECK_PREFIX],['latest_work',WORK_PREFIX],['pending_checks',CHECK_PREFIX],['pending_work',WORK_PREFIX]]) {
      require(Array.isArray(r[name]) && r[name].length<=MAX_ROWS,'SQL_RECEIPT_LIST_INVALID');
      arrays[name]=r[name].map(x=>cleanReceipt(x,prefix,now));
      require(new Set(arrays[name].map(x=>x.runId)).size===arrays[name].length,'DUPLICATE_RECEIPT_ROWS');
    }
    const pendingCheckCount=count(r.pending_check_count), pendingWorkCount=count(r.pending_work_count);
    require(pendingCheckCount!==null && pendingWorkCount!==null &&
      arrays.pending_checks.length===Math.min(pendingCheckCount,MAX_ROWS) && arrays.pending_work.length===Math.min(pendingWorkCount,MAX_ROWS) &&
      [...arrays.pending_checks,...arrays.pending_work].every(x=>!x.ackConfirmed), 'PENDING_INVENTORY_INCONSISTENT');
    const checkAck=r.last_check_ack===null?null:cleanReceipt(r.last_check_ack,CHECK_PREFIX,now);
    const workAck=r.last_work_ack===null?null:cleanReceipt(r.last_work_ack,WORK_PREFIX,now);
    require((checkAck===null||checkAck.ackConfirmed)&&(workAck===null||workAck.ackConfirmed),'LAST_ACK_INCONSISTENT');
    return {state:'AUTHENTICATED', ref:db.ref, observedAt:date(r.observed_at), pendingCheckCount,pendingWorkCount,
      latestChecks:arrays.latest_checks,latestWork:arrays.latest_work,pendingChecks:arrays.pending_checks,pendingWork:arrays.pending_work,
      lastCheckAck:checkAck,lastWorkAck:workAck,
      note:'ACK proves recorded receipt acceptance only; not current NeoIn health or completed work.'};
  } catch(e) { return {state:'UNAVAILABLE',reason:safeFailure(e)}; }
}
function readTrigger(record,now) {
  if(record.state!=='AUTHENTICATED') return {state:record.state,reason:record.reason};
  const r=record.data;
  if(!object(r)||r.trigger_id!==SCOPE.triggerId||r.function_slug!==SCOPE.functionSlug||r.function_path!==SCOPE.functionPath||r.type!=='schedule')
    return {state:'UNAVAILABLE',reason:'TRIGGER_SCOPE_MISMATCH'};
  if(typeof r.enabled!=='boolean'||!Number.isSafeInteger(r.version)||typeof r.schedule?.cron!=='string')
    return {state:'UNAVAILABLE',reason:'TRIGGER_SHAPE_INVALID'};
  const next=ms(r.next_run_at), cronMatch=r.schedule.cron===CRON;
  return {state:'AUTHENTICATED',ref:record.ref,observedAt:record.observedAt,enabled:r.enabled,version:r.version,
    cron:cronMatch?CRON:null,cronMatches:cronMatch,nextRunAt:iso(next),nextRunOverdue:r.enabled&&(next===null||next<now-SKEW_MS),
    scheduleState:r.enabled&&cronMatch&&next!==null&&next>=now-SKEW_MS?'ENABLED_EXPECTED_CADENCE':r.enabled?'ENABLED_MISMATCH_OR_OVERDUE':'DISABLED'};
}
function slotAt(t) {const slot=Math.floor((t-300000)/600000)*600000+300000;return t-slot<=ALIGNED_MS?slot:null;}
function routeEvidence(entry) {
  const a=object(entry.attributes)?entry.attributes:{};
  const paths=[a['http.route'],a['url.path'],a['http.target']].filter(x=>typeof x==='string');
  const triggers=[a['neon.trigger_id'],a['neon.function.trigger_id'],a['trigger.id']].filter(x=>typeof x==='string');
  const positive=paths.includes('/check')||triggers.includes(SCOPE.triggerId);
  const negative=paths.some(p=>p!=='/check')||triggers.some(t=>t!==SCOPE.triggerId);
  return positive&&!negative?'CHECK':negative?'OTHER_OR_CONFLICT':'UNATTRIBUTED';
}
function readLogs(record,now) {
  if(record.state!=='AUTHENTICATED') return {state:record.state,reason:record.reason};
  const d=record.data;
  if(!Array.isArray(d)||d.length>MAX_LOG_ROWS) return {state:'UNAVAILABLE',reason:'LOG_SHAPE_OR_LIMIT_INVALID'};
  const map=new Map();
  for(const x of d){
    if(!object(x)||x.service_name!==SERVICE||!['invoke begin','invoke end'].includes(x.message))continue;
    const t=ms(x.timestamp), inv=id(x.attributes?.['faas.invocation_id']);
    if(t===null||t<now-WINDOW_MS||t>now+SKEW_MS||!inv)continue;
    const old=map.get(inv)||{id:inv,begin:new Set(),end:new Set(),routes:new Set(),trace:id(x.trace_id)};
    old[x.message==='invoke begin'?'begin':'end'].add(t);old.routes.add(routeEvidence(x));
    if(old.trace!==id(x.trace_id))old.trace=null;
    map.set(inv,old);
  }
  const observed=[];
  for(const r of map.values()){
    const begin=r.begin.size===1?[...r.begin][0]:null,end=r.end.size===1?[...r.end][0]:null;
    const routes=r.routes;
    const route=routes.has('OTHER_OR_CONFLICT')?'OTHER_OR_CONFLICT':routes.has('CHECK')?'CHECK':'UNATTRIBUTED';
    const complete=begin!==null&&end!==null&&end>=begin;
    observed.push({invocationId:r.id,traceId:r.trace,startedAt:iso(begin),finishedAt:iso(end),completeInvocation:complete,route,
      alignedSlot:begin===null?null:iso(slotAt(begin))});
  }
  observed.sort((a,b)=>(ms(b.startedAt)??-1)-(ms(a.startedAt)??-1));
  const distinct=xs=>[...new Set(xs.filter(x=>x.completeInvocation&&x.alignedSlot!==null).map(x=>x.alignedSlot))].sort();
  const provenSlots=distinct(observed.filter(x=>x.route==='CHECK'));
  const proven=new Set(provenSlots);
  const scheduleAlignedUnattributedSlots=distinct(observed.filter(x=>x.route==='UNATTRIBUTED')).filter(s=>!proven.has(s));
  return {state:'AUTHENTICATED',ref:record.ref,observedAt:record.observedAt,windowStart:iso(now-WINDOW_MS),windowEnd:iso(now),
    observedFunctionInvocationCount:observed.length,completeFunctionInvocationCount:observed.filter(x=>x.completeInvocation).length,
    confirmedCheckSlots:provenSlots,scheduleAlignedUnattributedSlots,invocations:observed.slice(0,MAX_ROWS),
    note:'Shared function /wake and /check. Schedule alignment without trusted route or trigger ID is not proof of a /check invocation; invocation completion is not proof of NeoIn health.'};
}
function readProcess(record,now) {
  if(record.state!=='AUTHENTICATED') return {state:record.state,reason:record.reason};
  const d=record.data;
  if(!object(d)||d.target!=='NeoIn' || d.kind!=='DIRECT_PROCESS_OBSERVATION' || !fresh(ms(d.observedAt),now) ||
      !id(d.evidenceRef) || !['HEALTHY','STOPPED','ERROR','UNKNOWN'].includes(d.status))
    return {state:'UNAVAILABLE',reason:'DIRECT_PROCESS_EVIDENCE_INVALID'};
  return {state:'AUTHENTICATED',ref:record.ref,evidenceRef:d.evidenceRef,observedAt:date(d.observedAt),status:d.status};
}
function readMetadata(record) {
  if(record.state!=='AUTHENTICATED') return {state:record.state,reason:record.reason};
  const d=record.data;
  if(!object(d)||d.slug!==SCOPE.functionSlug||!Number.isSafeInteger(d.active_deployment?.id))return {state:'UNAVAILABLE',reason:'FUNCTION_METADATA_INVALID'};
  const dep=d.active_deployment,c=object(dep.config)?dep.config:{};
  const selected={};
  for(const k of ['NEO10_GATE','NEO10_INCIDENT_GATE','NEO10_INCIDENT_PROVIDER_POLICY','NEO10_CRON']) {
    if(own(c,k))selected[k]=(typeof c[k]==='string'&&/^[A-Z0-9_, *]{1,160}$/.test(c[k]))?c[k]:'[UNRECOGNIZED_VALUE]';
  }
  return {state:'AUTHENTICATED',ref:record.ref,observedAt:record.observedAt,deploymentId:dep.id,deploymentStatus:id(dep.status),runtime:id(dep.runtime),selectedConfig:selected};
}
function readResource(record) {
  if(record.state!=='AUTHENTICATED')return {state:record.state,reason:record.reason};
  const d=record.data;
  if(!object(d))return {state:'UNAVAILABLE',reason:'RESOURCE_EVIDENCE_INVALID'};
  return {state:'AUTHENTICATED',ref:record.ref,observedAt:record.observedAt,confirmedIncludedCapacity:d.confirmedIncludedCapacity===true,availableWorkers:count(d.availableWorkers),note:'No capacity or spend inferred from absent fields.'};
}

/** Readers are functions accepting {scope, signal, ...request}; each returns
 * {kind,scope,observedAt,ref,data}. A production adapter must authenticate the
 * envelope's actual payload (including role/ACL and read-only execution) in
 * authenticate; no provider is supplied here. sql data: {rows:[...snapshot]};
 * logs data: provider array; trigger data: provider get_trigger object;
 * process data: direct, independently authenticated NeoIn process observation.
 * Optional metadata and resources readers use their documented data shapes.
 * No HTTP or DB network API is used directly in this module.
 */
export async function diagnose({readers,authenticate,now=new Date(),timeoutMs=5000}={}) {
  if(!object(readers)||typeof authenticate!=='function')throw new TypeError('readers and authenticating trust boundary required');
  const t=ms(now);
  if(t===null||!Number.isSafeInteger(timeoutMs)||timeoutMs<1||timeoutMs>30000)throw new TypeError('invalid time or timeout');
  const base={scope:SCOPE,readOnly:true};
  // Independent calls run even when another read errors, stalls, or lacks ACK.
  const [sql,logs,trigger,process,metadata,resources]=await Promise.all([
    take('sql',readers.query,{...base,sql:READ_SNAPSHOT_SQL,params:[`${CHECK_PREFIX}%`,`${WORK_PREFIX}%`]},authenticate,t,timeoutMs),
    take('logs',readers.logs,{...base,startTime:iso(t-WINDOW_MS),endTime:iso(t),limit:MAX_LOG_ROWS,source:'function'},authenticate,t,timeoutMs),
    take('trigger',readers.trigger,{...base,triggerId:SCOPE.triggerId},authenticate,t,timeoutMs),
    take('process',readers.process,{...base,target:'NeoIn',observationOnly:true},authenticate,t,timeoutMs),
    take('metadata',readers.metadata,{...base,functionSlug:SCOPE.functionSlug},authenticate,t,timeoutMs),
    take('resources',readers.resources,base,authenticate,t,timeoutMs),
  ]);
  const receipts=readReceipts(sql,t), observed=readLogs(logs,t), schedule=readTrigger(trigger,t), direct=readProcess(process,t);
  const config=readMetadata(metadata), capacity=readResource(resources);
  const errors=[];
  for(const [source,record] of Object.entries({receipts,observed,schedule,direct,config,capacity})) if(record.state!=='AUTHENTICATED')errors.push({source,reason:record.reason});
  if(receipts.state==='AUTHENTICATED'&&receipts.pendingCheckCount>0)errors.push({source:'receipts',reason:'PENDING_CHECK_ACK',count:receipts.pendingCheckCount});
  if(receipts.state==='AUTHENTICATED'&&receipts.pendingWorkCount>0)errors.push({source:'receipts',reason:'PENDING_WORK_ACK',count:receipts.pendingWorkCount});
  if(schedule.state==='AUTHENTICATED'&&schedule.scheduleState!=='ENABLED_EXPECTED_CADENCE')errors.push({source:'trigger',reason:schedule.scheduleState});
  if(direct.state==='AUTHENTICATED'&&['STOPPED','ERROR'].includes(direct.status))errors.push({source:'process',reason:direct.status});
  const health=direct.state==='AUTHENTICATED'?direct.status:'UNKNOWN';
  return {kind:'NEO10_READ_ONLY_DIAGNOSIS',scope:SCOPE,observedAt:iso(t),health,
    healthBasis:direct.state==='AUTHENTICATED'?'DIRECT_AUTHENTICATED_PROCESS_OBSERVATION':'NO_AUTHENTICATED_DIRECT_PROCESS_OBSERVATION',
    journals:observed,errors,processes:{direct,schedule},last_successful:{checkAck:receipts.lastCheckAck??null,workAck:receipts.lastWorkAck??null,semantics:'Recorded ACK only'},
    configuration:config,resources:capacity,receipts,
    effectsPermitted:false,canInferRepairOrRestart:false,
    nextControlPolicy:'SCHEDULER_INDEPENDENT_OF_ACK_AND_REPAIR'};
}
