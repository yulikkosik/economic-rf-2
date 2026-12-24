/** Independent source-only diagnosis tests. Fake readers only, no Neon calls. */
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {diagnose, READ_SNAPSHOT_SQL, SCOPE, CRON} from './neon-diagnosis.mjs';

const now = new Date('2026-12-24T20:55:20.000Z');
const scheduled='2026-12-24T20:55:00.000Z';
const started='2026-12-24T20:55:03.000Z';
const ended='2026-12-24T20:55:04.000Z';
const baseReceipt={
  run_id:'NEO10-CHECK-REQUIRED-20261224-2055Z',scheduled_at:scheduled,
  started_at:started,status:'delivered',github_comment_id:'12345',github_created_at:started,
  ack_count:'0',match_count:'0',acknowledged_at:null,event_id:null,confirmed_ack:false
};
const row={
  observed_at:now.toISOString(),pending_check_count:'1',pending_work_count:'0',
  latest_checks:[baseReceipt],latest_work:[],pending_checks:[baseReceipt],pending_work:[],
  last_check_ack:null,last_work_ack:null,
};
function envelope(kind,data, overrides={}){
  return {kind,scope:SCOPE,observedAt:now.toISOString(),ref:'qa-fixture:'+kind,data,...overrides};
}
function invocation(attributes={}){
  return [
    {service_name:'neon-function/dot2coordwake',message:'invoke begin',timestamp:started,trace_id:'fixture-trace',attributes:{'faas.invocation_id':'fixture-invocation',...attributes}},
    {service_name:'neon-function/dot2coordwake',message:'invoke end',timestamp:ended,trace_id:'fixture-trace',attributes:{'faas.invocation_id':'fixture-invocation',...attributes}},
  ];
}
function readers(logs=invocation(), processStatus=null){
  const seen=[];
  const wrap=(kind,data)=>async request=>{
    seen.push({kind,request});
    assert.equal(request.readOnly,true);
    assert.deepEqual(request.scope,SCOPE);
    return envelope(kind,data);
  };
  return {seen,readers:{
    query:wrap('sql',{rows:[row]}),
    logs:wrap('logs',logs),
    trigger:wrap('trigger',{trigger_id:SCOPE.triggerId,function_slug:SCOPE.functionSlug,function_path:SCOPE.functionPath,type:'schedule',enabled:true,version:1,schedule:{cron:CRON},next_run_at:'2026-12-24T21:05:00.000Z'}),
    process:processStatus===null?undefined:wrap('process',{target:'NeoIn',kind:'DIRECT_PROCESS_OBSERVATION',observedAt:now.toISOString(),status:processStatus,evidenceRef:'qa-process-proof'}),
  }};
}
const authenticate=async (_kind,_envelope)=>true; // Test double; not a real trust boundary.

test('missing ACK + aligned log cannot prove stopped, healthy or /check route',async()=>{
  const f=readers();
  const d=await diagnose({...f,authenticate,now});
  assert.equal(d.health,'UNKNOWN');
  assert.deepEqual(d.journals.confirmedCheckSlots,[]);
  assert.deepEqual(d.journals.scheduleAlignedUnattributedSlots,[scheduled]);
  assert.ok(d.errors.some(x=>x.reason==='PENDING_CHECK_ACK'));
  assert.equal(d.receipts.pendingCheckCount,1);
  assert.equal(d.effectsPermitted,false);
  const q=f.seen.find(x=>x.kind==='sql').request;
  assert.equal(q.sql,READ_SNAPSHOT_SQL);
  assert.deepEqual(q.params,['NEO10-CHECK-%','VNEO-WAVES-%']);
  assert.doesNotMatch(q.sql, /\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CALL)\b/i);
});

test('authenticated healthy process remains healthy despite missing ACK',async()=>{
  const f=readers(invocation({'http.route':'/check'}),'HEALTHY');
  const d=await diagnose({...f,authenticate,now});
  assert.equal(d.health,'HEALTHY');
  assert.deepEqual(d.journals.confirmedCheckSlots,[scheduled]);
  assert.equal(d.receipts.pendingCheckCount,1);
});

test('conflicting route and trigger do not establish /check',async()=>{
  const f=readers(invocation({'http.route':'/wake','neon.trigger_id':SCOPE.triggerId}));
  const d=await diagnose({...f,authenticate,now});
  assert.deepEqual(d.journals.confirmedCheckSlots,[]);
  assert.deepEqual(d.journals.scheduleAlignedUnattributedSlots,[]);
  assert.equal(d.journals.invocations[0].route,'OTHER_OR_CONFLICT');
});

test('denied direct observation + SQL timeout do not suppress independent logs',async()=>{
  const f=readers(invocation({'http.route':'/check'}));
  f.readers.process=async()=>{throw Object.assign(new Error('private fixture detail'),{status:403});};
  f.readers.query=async request=>new Promise(resolve=>request.signal.addEventListener('abort',()=>resolve({}),{once:true}));
  const d=await diagnose({...f,authenticate,now,timeoutMs:20});
  assert.equal(d.health,'UNKNOWN');
  assert.equal(d.processes.direct.reason,'ACCESS_DENIED');
  assert.equal(d.receipts.reason,'TIMEOUT');
  assert.deepEqual(d.journals.confirmedCheckSlots,[scheduled]);
  assert.doesNotMatch(JSON.stringify(d),/private fixture detail/);
});

test('stale or foreign direct process cannot infer stop',async()=>{
  const f=readers();
  f.readers.process=async()=>envelope('process',{target:'NeoIn',kind:'DIRECT_PROCESS_OBSERVATION',observedAt:now.toISOString(),status:'STOPPED',evidenceRef:'qa-process-proof'},{scope:{...SCOPE,branchId:'other-branch'}});
  const d=await diagnose({...f,authenticate,now});
  assert.equal(d.health,'UNKNOWN');
  assert.equal(d.processes.direct.reason,'EVIDENCE_SCOPE_OR_REF_MISMATCH');
});

test('untrusted direct observation boolean flag does not prove health',async()=>{
  const f=readers(invocation(),'STOPPED');
  const d=await diagnose({...f,authenticate:async kind=>kind!=='process',now});
  assert.equal(d.health,'UNKNOWN');
  assert.equal(d.processes.direct.reason,'EVIDENCE_AUTHENTICATION_FAILED');
});
