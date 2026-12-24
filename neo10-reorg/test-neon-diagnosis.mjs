import {test} from 'node:test';
import assert from 'node:assert/strict';
import {diagnose,SCOPE,CRON,READ_SNAPSHOT_SQL} from './neon-diagnosis.mjs';

// All evidence in this test file is synthetic; no SQL, Neon or external provider invoked.
const NOW=new Date('2026-12-24T20:57:30.000Z');
const time=(s)=>new Date(NOW.getTime()+s*1000).toISOString();
const RECEIPT={run_id:'NEO10-CHECK-REQUIRED-20261224-1615Z',scheduled_at:'2026-12-24T16:15:00.000Z',started_at:'2026-12-24T16:15:04.047Z',status:'delivered',github_comment_id:'8039128385',github_created_at:'2026-12-24T16:15:04.000Z',acknowledged_at:null,event_id:null,ack_count:0,match_count:0,confirmed_ack:false};
const GOOD={...RECEIPT,run_id:'NEO10-CHECK-REQUIRED-20261224-1605Z',scheduled_at:'2026-12-24T16:05:00.000Z',started_at:'2026-12-24T16:05:04.162Z',github_created_at:'2026-12-24T16:05:04.000Z',github_comment_id:'8038857711',acknowledged_at:'2026-12-24T16:07:53.710Z',event_id:'synthetic-event',ack_count:1,match_count:1,confirmed_ack:true};
const WORK={...GOOD,run_id:'VNEO-WAVES-20261224-1745'};
function snapshot(){return {rows:[{observed_at:NOW.toISOString(),pending_check_count:'1',pending_work_count:'0',latest_checks:[RECEIPT,GOOD],pending_checks:[RECEIPT],latest_work:[WORK],pending_work:[],last_check_ack:GOOD,last_work_ack:WORK}]};}
function trigger(){return {trigger_id:SCOPE.triggerId,function_slug:SCOPE.functionSlug,function_path:'/check',type:'schedule',schedule:{cron:CRON},enabled:true,version:3582435,next_run_at:'2026-12-24T21:05:00.000Z'};}
function entries(inv,slot,route){let attributes={'faas.invocation_id':inv};if(route!==undefined)attributes['http.route']=route;const common={service_name:'neon-function/dot2coordwake',trace_id:'trace-'+inv,attributes};return [{...common,timestamp:new Date(Date.parse(slot)+3100).toISOString(),message:'invoke begin'},{...common,timestamp:new Date(Date.parse(slot)+4400).toISOString(),message:'invoke end'}];}
function sixTicks(route='NONE') {return ['20:05','20:15','20:25','20:35','20:45','20:55'].flatMap((s,i)=>entries('fixture-'+i,`2026-12-24T${s}:00Z`,route==='NONE'?undefined:route));}
function setup(overrides={}){
  const trusted=new WeakSet(),calls=[];
  const auth=(kind,envelope)=>trusted.has(envelope)&&envelope.kind===kind;
  function wrap(kind,data,extra={}) {const e={kind,scope:{...SCOPE},observedAt:NOW.toISOString(),ref:`synthetic-${kind}`,data:structuredClone(data),...extra};trusted.add(e);return e;}
  function reader(kind,data){return async request=>{calls.push({kind,request});assert.equal(request.readOnly,true);assert.deepEqual(request.scope,SCOPE);return wrap(kind,data);};}
  const readers={query:reader('sql',snapshot()),trigger:reader('trigger',trigger()),logs:reader('logs',sixTicks()),...overrides};
  return {trusted,calls,readers,wrap,auth,run:()=>diagnose({readers,authenticate:auth,now:NOW,timeoutMs:100})};
}

test('R01 / R13: pending ACK does not suppress independent SQL, logs or trigger reads',async()=>{
 const f=setup(),r=await f.run();
 assert.equal(r.health,'UNKNOWN');
 assert.equal(r.receipts.pendingCheckCount,1);assert.equal(r.receipts.pendingChecks[0].receiptState,'ACK_MISSING');
 assert.equal(r.last_successful.checkAck.runId,GOOD.run_id);
 assert.equal(r.processes.schedule.scheduleState,'ENABLED_EXPECTED_CADENCE');
 assert.deepEqual(new Set(f.calls.map(x=>x.kind)),new Set(['sql','logs','trigger']));
 assert.equal(r.effectsPermitted,false);assert.equal(r.canInferRepairOrRestart,false);
 assert.match(r.nextControlPolicy,/INDEPENDENT_OF_ACK/);
});

test('R03: exact read-only SQL and observed table/column scope; no side-effect SQL',async()=>{
 const f=setup();await f.run();const q=f.calls.find(x=>x.kind==='sql').request;
 assert.equal(q.sql,READ_SNAPSHOT_SQL);
 assert.deepEqual(q.params,['NEO10-CHECK-%','VNEO-WAVES-%']);assert.match(q.sql,/^WITH observed AS \(/);
 assert.match(q.sql,/public\.dot2_coord_wake_receipt/);assert.match(q.sql,/public\.dot2_coord_wake_ack/);
 assert.doesNotMatch(q.sql,/\b(?:INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|COPY|CALL)\b/i);
});

test('six observed completed invocations without route evidence are not confirmed /check ticks or health',async()=>{
 const f=setup(),r=await f.run();assert.equal(r.journals.completeFunctionInvocationCount,6);
 assert.equal(r.journals.scheduleAlignedUnattributedSlots.length,6);assert.deepEqual(r.journals.confirmedCheckSlots,[]);assert.equal(r.health,'UNKNOWN');
});

test('six authentic route-confirmed control slots still do not imply NeoIn health',async()=>{
 const f=setup();f.readers.logs=()=>f.wrap('logs',sixTicks('/check'));
 const r=await f.run();assert.equal(r.journals.confirmedCheckSlots.length,6);assert.deepEqual(r.journals.scheduleAlignedUnattributedSlots,[]);assert.equal(r.health,'UNKNOWN');
});

test('/wake is not a /check tick; duplicate invocations in the same slot counted once; incomplete invocation excluded',async()=>{
 const f=setup();f.readers.logs=()=>f.wrap('logs',[...entries('native','2026-12-24T20:55:00Z','/wake'),...entries('check1','2026-12-24T20:45:00Z','/check'),...entries('check2','2026-12-24T20:45:00Z','/check'),entries('partial','2026-12-24T20:35:00Z','/check')[0]]);
 const r=await f.run();assert.deepEqual(r.journals.confirmedCheckSlots,['2026-12-24T20:45:00.000Z']); assert.equal(r.journals.completeFunctionInvocationCount,3);
});

test('conflicting route metadata stays unconfirmed',async()=>{
 const f=setup();const x=entries('conflict','2026-12-24T20:55:00Z','/check');x[1].attributes={...x[1].attributes,'http.route':'/wake'};
 f.readers.logs=()=>f.wrap('logs',x);const r=await f.run();assert.equal(r.journals.invocations[0].route,'OTHER_OR_CONFLICT');assert.equal(r.journals.confirmedCheckSlots.length,0);
});

test('direct, authenticated process evidence can distinguish healthy, stopped, error',async()=>{
 for(const status of ['HEALTHY','STOPPED','ERROR']){
  const f=setup();f.readers.process=()=>f.wrap('process',{kind:'DIRECT_PROCESS_OBSERVATION',target:'NeoIn',observedAt:NOW.toISOString(),evidenceRef:'synthetic-process-evidence',status});
  const r=await f.run();assert.equal(r.health,status);assert.equal(r.healthBasis,'DIRECT_AUTHENTICATED_PROCESS_OBSERVATION');assert.equal(r.effectsPermitted,false);
 }
});

test('unverified or foreign process evidence cannot classify health',async()=>{
 const f=setup();f.readers.process=()=>({kind:'process',scope:SCOPE,observedAt:NOW.toISOString(),ref:'fake-process',data:{kind:'DIRECT_PROCESS_OBSERVATION',target:'NeoIn',observedAt:NOW.toISOString(),evidenceRef:'fake',status:'HEALTHY'},verified:true});
 let r=await f.run();assert.equal(r.health,'UNKNOWN');assert.equal(r.processes.direct.reason,'EVIDENCE_AUTHENTICATION_FAILED');
 f.readers.process=()=>f.wrap('process',{kind:'DIRECT_PROCESS_OBSERVATION',target:'foreign',observedAt:NOW.toISOString(),evidenceRef:'fake',status:'HEALTHY'});
 r=await f.run();assert.equal(r.health,'UNKNOWN');assert.equal(r.processes.direct.reason,'DIRECT_PROCESS_EVIDENCE_INVALID');
});

test('reject stale direct evidence and stale provider envelope',async()=>{
 const f=setup();f.readers.process=()=>f.wrap('process',{kind:'DIRECT_PROCESS_OBSERVATION',target:'NeoIn',observedAt:time(-121),evidenceRef:'old',status:'HEALTHY'});
 f.readers.logs=()=>f.wrap('logs',sixTicks(),{observedAt:time(-121)});
 const r=await f.run();assert.equal(r.health,'UNKNOWN');assert.equal(r.journals.reason,'EVIDENCE_STALE_OR_FUTURE');assert.equal(r.processes.direct.reason,'DIRECT_PROCESS_EVIDENCE_INVALID');
});

test('DB permission denial and malformed logs are recorded while trigger diagnosis continues',async()=>{
 const f=setup();f.readers.query=()=>{throw Object.assign(new Error('sensitive connection details'),{code:'42501'});};f.readers.logs=()=>f.wrap('logs',{invalid:[]});
 const r=await f.run();assert.equal(r.receipts.reason,'ACCESS_DENIED');assert.equal(r.journals.reason,'LOG_SHAPE_OR_LIMIT_INVALID');assert.equal(r.processes.schedule.enabled,true);assert.doesNotMatch(JSON.stringify(r),/sensitive connection/);
});

test('mismatching / duplicate ACK must not be confirmed and no uncaught raw error',async()=>{
 const f=setup();let s=snapshot();let x={...RECEIPT,ack_count:2,match_count:1,acknowledged_at:'2026-12-24T16:16:00Z',event_id:'duplicate',confirmed_ack:false};s.rows[0].latest_checks=[x,GOOD];s.rows[0].pending_checks=[x];f.readers.query=()=>f.wrap('sql',s);
 let r=await f.run();assert.equal(r.receipts.pendingChecks[0].receiptState,'ACK_MISMATCH_OR_NOT_DELIVERED');assert.equal(r.health,'UNKNOWN');
 x={...x,confirmed_ack:true};s.rows[0].latest_checks=[x,GOOD];f.readers.query=()=>f.wrap('sql',s);r=await f.run();assert.equal(r.receipts.reason,'ACK_PROOF_INCONSISTENT');
});

test('trigger foreign scope or mismatched cadence not reported expected',async()=>{
 const f=setup();f.readers.trigger=()=>f.wrap('trigger',{...trigger(),function_path:'/wake'});let r=await f.run();assert.equal(r.processes.schedule.reason,'TRIGGER_SCOPE_MISMATCH');
 f.readers.trigger=()=>f.wrap('trigger',{...trigger(),schedule:{cron:'* * * * *'}});r=await f.run();assert.equal(r.processes.schedule.scheduleState,'ENABLED_MISMATCH_OR_OVERDUE');assert.equal(r.health,'UNKNOWN');
});

test('a stalled reader times out while others are collected and later calls independent',async()=>{
 const f=setup();let abort=false;f.readers.query=({signal})=>new Promise(()=>signal.addEventListener('abort',()=>{abort=true;},{once:true}));
 const r=await diagnose({readers:f.readers,authenticate:f.auth,now:NOW,timeoutMs:10});assert.equal(abort,true);assert.equal(r.receipts.reason,'TIMEOUT');assert.equal(r.processes.schedule.enabled,true);assert.equal(r.journals.completeFunctionInvocationCount,6);
 f.readers.query=()=>f.wrap('sql',snapshot());const again=await f.run();assert.equal(again.receipts.pendingCheckCount,1);
});

test('metadata whitelist excludes secrets, quotas unknown when not verified',async()=>{
 const f=setup();f.readers.metadata=()=>f.wrap('metadata',{slug:SCOPE.functionSlug,active_deployment:{id:169,status:'completed',runtime:'nodejs24',secrets:{DATABASE_URL:'sensitive'},config:{NEO10_GATE:'DISABLED',NEO10_INCIDENT_GATE:'APPROVED_INCIDENT_NOTIFICATION_ONLY',NEO10_INCIDENT_PROVIDER_POLICY:'ONE_NOTIFICATION_ATTEMPT_PROVIDER_ENFORCED',DOT2_COORD_GITHUB_TOKEN:'sensitive'}}});
 const r=await f.run();assert.equal(r.configuration.deploymentId,169);assert.equal(r.configuration.selectedConfig.NEO10_GATE,'DISABLED');assert.doesNotMatch(JSON.stringify(r),/sensitive|DATABASE_URL|GITHUB_TOKEN/);assert.equal(r.resources.state,'UNAVAILABLE');
});

test('foreign SQL scope and malformed pending inventory fail closed',async()=>{
 const f=setup();f.readers.query=()=>f.wrap('sql',snapshot(),{scope:{...SCOPE,branchId:'foreign'}});let r=await f.run();assert.equal(r.receipts.reason,'EVIDENCE_SCOPE_OR_REF_MISMATCH');assert.equal(r.health,'UNKNOWN');
 let s=snapshot();s.rows[0].pending_check_count='2';f.readers.query=()=>f.wrap('sql',s);r=await f.run();assert.equal(r.receipts.reason,'PENDING_INVENTORY_INCONSISTENT');
});
