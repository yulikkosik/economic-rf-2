// Run with Node 24 and @neon/functions pinned to 0.11.0. No network or secrets.
import assert from "node:assert/strict";
import {parseTriggerDelivery} from '@neon/functions/triggers';
import {makeEngieHostedIngress as make} from './engie_hosted_ingress.mjs';
const slot='2026-12-21T15:20:00.000Z';
const payload={version:1,invocation_id:'test-1',trigger:{id:'trigger-deb6f8cb-fc0d-48a9-9109-c768f983655c',name:'engie-wake63-10m',type:'schedule'},data:{scheduled_at:slot}};
const normal={method:'POST',url:'http://localhost:3000/',header:'test-1',payload};
const rows=[
 [normal,true],
 [{...normal,url:'https://functions.example/'},true],
 [{...normal,payload:{...payload,data:{scheduled_at:slot.replace('.000','')}}},true],
 [{...normal,url:'https://functions.example/path'},false,'wrong_route'],
 [{...normal,url:'https://functions.example/?x=1'},false,'wrong_route'],
 [{...normal,method:'GET'},false,'wrong_route'],
 [{...normal,header:''},false,'missing_header'],
 [{...normal,header:'other'},false,'invocation_id_mismatch'],
 [{...normal,payload:null},false,'invalid_body'],
 [{...normal,payload:{...payload,trigger:{...payload.trigger,id:'another'}}},false,'wrong_trigger'],
 [{...normal,payload:{...payload,data:{scheduled_at:'2026-12-21T15:21:00Z'}}},false,'invalid_slot'],
 [{...normal,payload:{...payload,data:{scheduled_at:'2026-12-21T15:10:00Z'}}},false,'outside_window'],
];
for(const [fixture,ok,why] of rows) {
 let reason;
 const guard=make({parseTriggerDelivery,clock:()=>Date.parse(slot)+2000,onReject:x=>reason=x});
 const out=await guard({method:fixture.method,url:fixture.url,headers:new Headers({'x-neon-trigger-invocation-id':fixture.header}),json:async()=>fixture.payload});
 assert.equal(out.allowed,ok,why);
 if(ok)assert.equal(out.scheduledAt,slot);else assert.equal(reason,why);
}
console.log(rows.length+' tests using pinned Neon SDK passed');
