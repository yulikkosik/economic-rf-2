import assert from "node:assert/strict";
import {test} from "node:test";
import {makeWakeFunction} from "./engie_wake_function.mjs";
import {makeEngieHostedIngress} from "./engie_hosted_ingress.mjs";
import {createEngieGitHubTransport} from "./engie_github_transport.mjs";

const id="trigger-deb6f8cb-fc0d-48a9-9109-c768f983655c";
const t="2026-12-21T13:20:00.000Z";
const t2="2026-12-21T13:30:00.000Z";
const request=(at=t, headers={"x-neon-trigger-invocation-id":"test-invocation"})=>
  new Request("https://fixture.example/",{method:"POST",headers,body:JSON.stringify({at})});
function fixture() {
  const sent=[],logs=[],claims=new Set(),receipts=new Map();
  let now=Date.parse(t)+1000, mode="ok";
  // The parser and the claim store are fixtures, not a real Neon proxy or durable backend.
  const deps={
    verifyOccurrence:makeEngieHostedIngress({clock:()=>now,parseTriggerDelivery:async r=>{
      const {at}=await r.json();
      return {ok:true,invocation:{type:"schedule",trigger:{id,name:"engie-wake63-10m"},data:{scheduledAt:at}}};
    }}),
    atomicClaim:async key=>{
      if(claims.has(key)) return {state:"duplicate",key};
      claims.add(key);return {state:"won",key};
    },
    recordResult:async (key,result)=>{receipts.set(key,result);return true;},
    postComment:createEngieGitHubTransport({readSecret:async()=>"github_pat_"+"X".repeat(40),http:async(url,req)=>{
      assert.equal(url,"https://api.github.com/repos/yulikkosik/economic-rf-2/issues/63/comments");
      assert.equal(req.redirect,"error");
      const {body}=JSON.parse(req.body);sent.push(body);
      if(mode==="timeout") throw new Error("synthetic network uncertainty");
      if(mode==="bad_author") return Response.json({id:99,body,user:{id:9}},{status:201});
      return Response.json({id:99,body,user:{id:368142780},html_url:"https://github.com/yulikkosik/economic-rf-2/pull/63#issuecomment-99"},{status:201});
    }}),
    log:x=>logs.push(x),
    makeResponse:(body,status)=>Response.json(body,{status})
  };
  return {app:makeWakeFunction(deps),deps,sent,receipts,logs,setMode:v=>{mode=v;},advance:at=>{now=Date.parse(at)+1000;}};
}
const state=async r=>(await r.json()).state;
test("valid scheduled signal reaches the fixed PR with one exact marker",async()=>{
  const x=fixture();assert.equal(await state(await x.app.fetch(request())),"published");
  assert.deepEqual(x.sent,["ENGIE-WAKE NEON63 "+t]);assert.equal(x.receipts.size,1);
});
test("public or stale requests never publish",async()=>{
  const x=fixture();assert.equal(await state(await x.app.fetch(request(t,{}))),"rejected");
  x.advance(t2);assert.equal(await state(await x.app.fetch(request(t))),"rejected");
  assert.equal(x.sent.length,0);
});
test("two deliveries of the same slot produce exactly one POST in the fixture",async()=>{
  const x=fixture();
  const results=await Promise.all([x.app.fetch(request()),x.app.fetch(request())]);
  assert.deepEqual((await Promise.all(results.map(state))).sort(),["held_duplicate","published"]);
  assert.equal(x.sent.length,1);
});
test("a separated ten-minute slot is not mistaken for a repeat",async()=>{
  const x=fixture();assert.equal(await state(await x.app.fetch(request())),"published");
  x.advance(t2);assert.equal(await state(await x.app.fetch(request(t2))),"published");
  assert.deepEqual(x.sent,["ENGIE-WAKE NEON63 "+t,"ENGIE-WAKE NEON63 "+t2]);
});
test("a timeout never causes a second POST to the same occurrence",async()=>{
  const x=fixture();x.setMode("timeout");
  assert.equal(await state(await x.app.fetch(request())),"held_publication");
  assert.equal(await state(await makeWakeFunction(x.deps).fetch(request())),"held_duplicate");
  assert.equal(x.sent.length,1);
});
test("a response from the wrong identity is not a receipt",async()=>{
  const x=fixture();x.setMode("bad_author");
  assert.equal(await state(await x.app.fetch(request())),"held_publication");
  assert.equal(x.receipts.values().next().value.confirmed,false);
  assert.deepEqual(x.logs,[{kind:"engie_wake",decision:"held_publication"}]);
});
