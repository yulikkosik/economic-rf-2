import assert from "node:assert/strict";
import {makeShadowAdmission} from "./shadow_admission.mjs";
const stamp="2026-12-20T22:10:00Z";
const instant=Date.parse(stamp);
const e={projectId:"p",branchId:"b",functionSlug:"f",path:"/",triggerName:"t",triggerId:"trigger-00000000-0000-0000-0000-000000000001"};
const body={version:1,invocation_id:"id_1",trigger:{id:e.triggerId,type:"schedule",name:"t"},data:{scheduled_at:stamp}};
const r={method:"POST",header:"id_1",body,nowMs:instant+6000};
let claims=0, lookups=0;
const good=(key)=>({...key,state:"allowed",observedMs:instant+4000,expiresMs:instant+10000});
const opts={boundary:()=> "verified_neon_context",scope:e,expected:e,readCapacity:(k)=>{lookups++;return good(k);},claimShadow:()=>{claims++;return "claim_fixture_only";}};
const run=(o={},q=r)=>makeShadowAdmission({...opts,...o})(q);
for(const [o,q,state] of [
 [{},r,"claim_fixture_only"],
 [{},{...r,method:"GET"},"invalid_request"],
 [{boundary:()=>null},r,"unverified_ingress"],
 [{},{...r,nowMs:instant+121000},"outside_fresh_window"],
 [{},{...r,nowMs:instant-2001},"outside_fresh_window"],
 [{readCapacity:()=>null},r,"capacity_unverified"],
 [{readCapacity:k=>({...good(k),marker:"DOT-WAKE"})},r,"capacity_unverified"],
 [{readCapacity:k=>({...good(k),invocationId:"different"})},r,"capacity_unverified"],
 [{readCapacity:k=>({...good(k),observedMs:instant-40000})},r,"capacity_unverified"],
 [{readCapacity:k=>({...good(k),expiresMs:r.nowMs})},r,"capacity_unverified"],
 [{readCapacity:k=>({...good(k),state:"capped"})},r,"capacity_capped"],
 [{claimShadow:()=> "already_claimed"},r,"already_claimed"],
 [{claimShadow:()=> "unknown_hold"},r,"unknown_hold"],
 [{claimShadow:()=>{throw Error("unknown");}},r,"dependency_uncertain"],
 [{claimShadow:()=> "sent"},r,"claim_unverified"],
]) {
 const previous=claims;
 const out=await run(o,q);
 assert.deepEqual(out,{state,wouldClaim:state==="claim_fixture_only",sent:false});
 assert.equal(claims-previous,state==="claim_fixture_only"?1:0);
}
assert.equal(lookups,5);
console.log("15 offline integrated shadow checks passed; 0 sends.");
