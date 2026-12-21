import assert from "node:assert/strict";
import {readPriorEngie} from "./neon_slot_adapter.mjs";

const expected={repositoryId:1493642304,pr:63,authorId:368142780};
const meta={...expected,event:"created",topLevel:true};
const missed=[
  {
    "attempt": "2026-12-21T06:30:06.223Z",
    "prior": [
      {
        "id": 7903573408,
        "t": "2026-12-21T06:20:04Z",
        "k": "ENGIE-WAKE",
        "d": 602.223
      },
      {
        "id": 7903601869,
        "t": "2026-12-21T06:21:30Z",
        "k": "DOT-WAKE",
        "d": 516.223
      }
    ]
  },
  {
    "attempt": "2026-12-21T11:20:03.657Z",
    "prior": [
      {
        "id": 7910092516,
        "t": "2026-12-21T11:10:04Z",
        "k": "ENGIE-WAKE",
        "d": 599.657
      },
      {
        "id": 7910264864,
        "t": "2026-12-21T11:16:45Z",
        "k": "DOT-WAKE",
        "d": 198.657
      }
    ]
  },
  {
    "attempt": "2026-12-21T11:50:03.677Z",
    "prior": [
      {
        "id": 7910821810,
        "t": "2026-12-21T11:40:03Z",
        "k": "ENGIE-WAKE",
        "d": 600.677
      },
      {
        "id": 7910867741,
        "t": "2026-12-21T11:42:01Z",
        "k": "DOT-WAKE",
        "d": 482.677
      },
      {
        "id": 7910909524,
        "t": "2026-12-21T11:43:50Z",
        "k": "DOT-WAKE",
        "d": 373.677
      }
    ]
  }
];
const marker=(slot)=>"ENGIE-WAKE NEON63 "+slot;
const floor=(when)=>new Date(Math.floor(Date.parse(when)/600000)*600000).toISOString();
const sameSlot=(prior,slot)=>prior.some(([body,metadata])=>readPriorEngie(body,metadata,expected)===slot);
for (const {attempt,prior} of missed) {
  const slot=floor(attempt);
  const comments=prior.map(row=>[row.k==="ENGIE-WAKE"?marker(floor(row.t)):"DOT-WAKE unrelated",meta]);
  assert(prior.some(row=>row.k==="DOT-WAKE"&&row.d<600));
  assert.equal(sameSlot(comments,slot),false);
  assert.equal(sameSlot([...comments,[marker(slot),meta]],slot),true);
  assert.equal(sameSlot([...comments,[marker(slot),{...meta,authorId:1}]],slot),false);
  assert.equal(sameSlot([...comments,[marker(slot),{...meta,pr:64}]],slot),false);
  assert.equal(sameSlot([...comments,[marker(slot),{...meta,topLevel:false}]],slot),false);
  console.log("candidate exact-slot replay PASS "+slot);
}
assert.equal(missed.length,3);
