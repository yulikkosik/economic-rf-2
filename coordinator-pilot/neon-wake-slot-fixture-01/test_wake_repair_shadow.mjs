import assert from "node:assert/strict";
import {makeWakeRepairShadow} from "./wake_repair_shadow.mjs";
const scope={projectId:"fixture-project",branchId:"fixture-branch",functionSlug:"wake-shadow",path:"/"};
const triggerId="trigger-00000000-0000-0000-0000-000000000001";
const trustedRepoScope={repositoryId:1,pr:63,authorId:2};
const meta={...trustedRepoScope,event:"created",topLevel:true};
const slot="2026-12-21T12:10:00.000Z";
const method="POST",header="test-invocation",nowMs=Date.parse(slot)+4000;
const body={version:1,invocation_id:header,trigger:{type:"schedule",id:triggerId,name:"fixture"},data:{scheduled_at:slot}};
const good={scope:trustedRepoScope,coverage:{...trustedRepoScope,completeForOccurrence:true,occurrence:slot},observations:[{body:"DOT-WAKE unrelated",metadata:meta}]};
const input={method,header,body,scope,nowMs};
async function check(name,outcome,total,extra={},req=input) {
  let claims=0;
  const gate=makeWakeRepairShadow({trustedRepoScope,expectedTrigger:{...scope,triggerId,triggerName:"fixture"},
    verifyBoundary:()=> "verified_neon_context",readHistory:()=>good,
    previewClaim:()=>{claims++;return "claim_fixture_only";},...extra});
  const v=await gate(req);
  assert.deepEqual(v,{state:outcome,sent:false,publishAuthorized:false},name);
  assert.equal(claims,total,name);
  console.log("PASS "+name);
}
await check("different marker, fresh slot","would_claim_in_shadow",1);
await check("same occurrence","same_exact_occurrence",0,{readHistory:()=>({...good,observations:[{body:"ENGIE-WAKE NEON63 "+slot,metadata:meta}]})});
await check("paginated history incomplete","history_incomplete",0,{readHistory:()=>({...good,coverage:null})});
await check("unverified ingress","unverified_ingress",0,{verifyBoundary:()=>null});
await check("wrong method","invalid_request",0,{}, {...input,method:"GET"});
await check("stale occurrence","outside_shadow_window",0,{}, {...input,nowMs:nowMs+130000});
await check("history dependency failed","dependency_uncertain",0,{readHistory:()=>{throw Error("temporary");}});
