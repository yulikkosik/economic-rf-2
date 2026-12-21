// Offline consumer for the pinned #61 read-only callee. This is never a writer.
// Use only trusted GitHub needs values from the same invocation, not user JSON.
export function inspectQueueHandoff(needs) {
  const hold = reason => ({status:'hold', reason, dispatch:false, mayWrite:false});
  const p = needs?.pin_queue, q = needs?.preflight;
  if (p?.result !== 'success') return hold('pin_incomplete');
  const revision = p.outputs?.queue_revision;
  if (typeof revision !== 'string' || revision.length !== 40 || !/^[0-9a-f]{40}$/.test(revision))
    return hold('invalid_pin');
  if (q?.result !== 'success') return hold('preflight_incomplete');
  if (q.outputs?.queue_revision !== revision) return hold('revision_mismatch');
  if (q.outputs.approved_count !== '0') return hold('expected_explicit_empty_result');
  return {status:'confirmed_empty', revision, dispatch:false, mayWrite:false};
}
export function selfTest() {
  const revision='a'.repeat(40);
  const pin_queue={result:'success',outputs:{queue_revision:revision}};
  const preflight={result:'success',outputs:{queue_revision:revision,approved_count:'0'}};
  const good={pin_queue,preflight};
  const output=(p)=>({...good,preflight:{...preflight,outputs:{...preflight.outputs,...p}}});
  const cases=[
    [good,'confirmed_empty'],
    [null,'pin_incomplete'],
    [{preflight},'pin_incomplete'],
    [{...good,pin_queue:{...pin_queue,result:'failure'}},'pin_incomplete'],
    [{...good,pin_queue:{result:'success'}},'invalid_pin'],
    [{...good,pin_queue:{result:'success',outputs:{queue_revision:'a'.repeat(40)+'\n'}}},'invalid_pin'],
    [{...good,pin_queue:{result:'success',outputs:{queue_revision:'A'.repeat(40)}}},'invalid_pin'],
    [{pin_queue},'preflight_incomplete'],
    [{...good,preflight:{...preflight,result:'skipped'}},'preflight_incomplete'],
    [{...good,preflight:{...preflight,result:'failure'}},'preflight_incomplete'],
    [{...good,preflight:{...preflight,result:'cancelled'}},'preflight_incomplete'],
    [{...good,preflight:{...preflight,result:true}},'preflight_incomplete'],
    [{...good,preflight:{result:'success'}},'revision_mismatch'],
    [output({queue_revision:'b'.repeat(40)}),'revision_mismatch'],
    [output({approved_count:0}),'expected_explicit_empty_result'],
    [output({approved_count:''}),'expected_explicit_empty_result'],
    [output({approved_count:undefined}),'expected_explicit_empty_result'],
    [output({approved_count:' 0'}),'expected_explicit_empty_result'],
    [output({approved_count:'00'}),'expected_explicit_empty_result'],
    [output({approved_count:'1'}),'expected_explicit_empty_result']
  ];
  for (const [input,want] of cases) {
    const r=inspectQueueHandoff(input);
    if ((r.reason??r.status)!==want || r.dispatch!==false || r.mayWrite!==false ||
      (want==='confirmed_empty'?r.revision!==revision:'revision' in r)) throw Error('queue handoff regression');
  }
  return cases.length;
}
