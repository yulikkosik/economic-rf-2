import assert from "node:assert/strict";
import {inspectWakeHistory} from "./wake_history_filter_candidate.mjs";
const scope={repositoryId:1493642304,pr:63,authorId:368142780};
const marker=(slot)=>"ENGIE-WAKE NEON63 "+slot;
const note=(body,override={})=>({body,metadata:{...scope,event:"created",topLevel:true,...override}});
const stamp=(h,m)=>"2026-12-21T"+h+":"+m+":00.000Z";
const rows=[["06","20","30"],["11","10","20"],["11","40","50"],["12","00","10"]];
for(const [h,previous,current] of rows) {
  const scheduledAt=stamp(h,current);
  const observations=[note(marker(stamp(h,previous))),note("DOT-WAKE separate task")];
  const coverage={...scope,completeForOccurrence:true,occurrence:scheduledAt};
  const args={scheduledAt,scope,observations,trustedScope:scope,coverage};
  assert.deepEqual(inspectWakeHistory(args),{state:"not_seen",reason:"no_exact_occurrence_in_complete_history",publishAuthorized:false});
  assert.equal(inspectWakeHistory({...args,coverage:null}).state,"hold");
  assert.equal(inspectWakeHistory({...args,coverage:{...coverage,occurrence:stamp(h,previous)}}).state,"hold");
  assert.equal(inspectWakeHistory({...args,observations:[...observations,note(marker(scheduledAt))]}).state,"duplicate");
  assert.equal(inspectWakeHistory({...args,observations:[...observations,note(marker(scheduledAt),{authorId:1})]}).state,"not_seen");
  assert.equal(inspectWakeHistory({...args,observations:[...observations,note(marker(scheduledAt),{topLevel:false})]}).state,"not_seen");
  assert.equal(inspectWakeHistory({...args,scope:{...scope,pr:64}}).state,"hold");
  console.log("PASS "+scheduledAt);
}
