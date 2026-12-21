import test from 'node:test';
import assert from 'node:assert/strict';
import {createDotSender} from './dot_neon_sender.mjs';
const trigger='trigger-00000000-0000-4000-8000-000000000001';
const slot='2026-12-21T15:47:00.000Z';
const verified={allowed:true,triggerId:trigger,scheduledAt:slot};
function setup(p={}) {
 const keys=new Set(),posts=[];
 const f=createDotSender({expectedTrigger:trigger,clock:()=>Date.parse(slot)+100,
 authorize:async()=>verified,token:async()=>'github_pat_'+'x'.repeat(36),
 claim:async key=>{if(keys.has(key))return 'duplicate';keys.add(key);return 'won'},
 transport:async x=>{posts.push(x);return {status:201,authorId:368142780,commentId:63,body:x.body}},...p});
 return {f,posts,keys};
}
test('post the same leading marker as Engie on exactly PR 63; duplicate held',async()=>{
 const {f,posts}=setup(); assert.deepEqual((await Promise.all([f(),f()])).sort(),['held_claim','published']);
 assert.equal(posts.length,1);
 assert.equal(posts[0].body,'DOT-WAKE NEON63 '+slot);
 assert.equal(posts[0].endpoint,'https://api.github.com/repos/yulikkosik/economic-rf-2/issues/63/comments');
});
for (const [name,patch] of [
 ['unverified',{authorize:async()=>({allowed:false})}],['different trigger',{authorize:async()=>({...verified,triggerId:'wrong'})}],
 ['old',{clock:()=>Date.parse(slot)+120001}],['future',{clock:()=>Date.parse(slot)-1}],
 ['invalid date',{authorize:async()=>({...verified,scheduledAt:'2026-02-30T15:47:00.000Z'})}],
]) test(name,async()=>{const {f,keys,posts}=setup(patch);assert.equal(await f(),'rejected');assert.equal(keys.size,0);assert.equal(posts.length,0)});
test('authentication missing',async()=>{const {f,keys,posts}=setup({token:async()=>null});assert.equal(await f(),'held_auth');assert.equal(keys.size,0);assert.equal(posts.length,0)});
test('uncertainty does not retry',async()=>{let tries=0;const {f}=setup({transport:async()=>{tries++;throw Error()}});assert.equal(await f(),'held_publication');assert.equal(await f(),'held_claim');assert.equal(tries,1)});
test('unexpected author fails confirmation',async()=>{const {f}=setup({transport:async x=>({status:201,authorId:1,commentId:2,body:x.body})});assert.equal(await f(),'held_publication')});
