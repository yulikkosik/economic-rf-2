import assert from "node:assert/strict";
import {makeDryRunHandler, occurrenceKey, ROUTE} from "./handler.mjs";

const trigger = "trigger-00000000-0000-4000-8000-000000000001";
const other = "trigger-00000000-0000-4000-8000-000000000002";
const stamp = "2026-12-20T16:09:00Z";
const canary = "synthetic-private-marker-do-not-echo";
const env = {mode: "review_only", expectedTriggerId: trigger};
let seen;
let original;
// The SDK shapes below are simulated; this Request header is not real authentication.
async function stubParser(req) {
  assert.equal(req, original);
  seen = req;
  const header = req.headers.get("x-neon-trigger-invocation-id");
  if (!header) return {ok:false,error:"missing_header"};
  let payload;
  try { payload = await req.clone().json(); }
  catch { return {ok:false,error:"invalid_body"}; }
  if (payload.throw) throw new Error(canary);
  if (payload.invocation_id !== header) return {ok:false,error:"invocation_id_mismatch"};
  return {ok:true,invocation:{type:payload.trigger.type,trigger:payload.trigger,
                              data:{scheduledAt:payload.data.scheduled_at}}};
}
const handler = makeDryRunHandler({parseTriggerDelivery:stubParser, environment:env});

function request({route=ROUTE, method="POST", header=canary, type="schedule", id=trigger,
                  at=stamp, malformed=false, raise=false}={}) {
  const payload={version:1,invocation_id:canary,trigger:{id,type},data:{scheduled_at:at},throw:raise};
  return new Request("https://example.invalid"+route,{method,headers:header
    ? {"x-neon-trigger-invocation-id":header} : {},
    body:method==="POST" ? (malformed ? "{broken" : JSON.stringify(payload)) : undefined});
}
const settings = [
  ["verified exact schedule",{},200,"verified_schedule_dry_run_only",handler,true],
  ["same-slot canonical spelling",{at:"2026-12-20T16:09:00.000Z"},200,"verified_schedule_dry_run_only",handler,true],
  ["malformed payload",{malformed:true},400,"invalid_delivery",handler,true],
  ["missing platform credential",{header:null},401,"unverified_delivery",handler,true],
  ["header/body mismatch",{header:"other-id"},401,"unverified_delivery",handler,true],
  ["thrown verifier detail hidden",{raise:true},401,"unverified_delivery",handler,true],
  ["wrong route",{route:"/not-dry-run"},404,"wrong_route",handler,false],
  ["query disabled",{route:ROUTE+"?secret="+canary},404,"wrong_route",handler,false],
  ["wrong method",{method:"GET"},405,"wrong_method",handler,false],
  ["unexpected trigger type",{type:"storage_object_created"},400,"wrong_trigger_type",handler,true],
  ["out-of-scope trigger ID",{id:other},403,"wrong_trigger",handler,true],
  ["invalid calendar rollover",{at:"2026-02-30T16:09:00Z"},400,"invalid_slot",handler,true],
  ["non-UTC time",{at:"2026-12-20T16:09:00+01:00"},400,"invalid_slot",handler,true],
  ["timestamp not a scheduled minute",{at:"2026-12-20T16:09:01Z"},400,"invalid_slot",handler,true],
  ["missing environment",{},403,"closed_unconfigured",makeDryRunHandler({parseTriggerDelivery:stubParser}),false],
  ["missing verifier",{},403,"closed_unconfigured",makeDryRunHandler({environment:env}),false],
  ["unsafe mode",{},403,"closed_unconfigured",makeDryRunHandler({parseTriggerDelivery:stubParser,
     environment:{...env,mode:"live"}}),false]
];
for (const [name,options,status,disposition,fn,passesOriginal] of settings) {
  seen=undefined;
  original=request(options);
  const response=await fn(original);
  assert.ok(response instanceof Response);
  assert.equal(response.status,status);
  assert.equal(response.headers.get("cache-control"),"no-store");
  const raw=await response.text();
  for (const privateValue of [canary, trigger, other, stamp]) assert.ok(!raw.includes(privateValue));
  assert.deepEqual(JSON.parse(raw),{disposition,sent:false,launch_authorized:false});
  assert.equal(seen===original,passesOriginal);
  assert.equal(original.bodyUsed,false);
  console.log("PASS",name);
}
assert.equal(occurrenceKey(trigger,stamp), occurrenceKey(trigger,"2026-12-20T16:09:00.000Z"));
assert.notEqual(occurrenceKey(trigger,stamp), occurrenceKey(other,stamp));
assert.notEqual(occurrenceKey(trigger,stamp), occurrenceKey(trigger,"2026-12-20T16:10:00Z"));
console.log("PASS 17 native-HTTP cases and 3 slot comparisons; offline mocked verifier, no actual transport");
