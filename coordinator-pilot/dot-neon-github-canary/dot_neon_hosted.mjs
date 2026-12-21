import {S3Client, PutObjectCommand} from '@aws-sdk/client-s3';
import {parseTriggerDelivery} from '@neon/functions/triggers';
import {createDotSender} from './dot_neon_sender.mjs';
const expectedName='dot-github-wake-probe';
const endpoint='https://br-aged-resonance-bh3em6gx.storage.c-10.eu-central-1.aws.neon.tech';
let client;
const respond=(state,status=200)=>Response.json({state},{status,headers:{'cache-control':'no-store'}});
async function authorize(req){
 if(req.method!=='POST'||new URL(req.url).pathname!=='/dot-wake'||!req.headers.get('x-neon-trigger-invocation-id'))return null;
 const r=parseTriggerDelivery({headers:req.headers,body:await req.json()});
 const v=r?.invocation;
 if(!r.ok||v?.type!=='schedule'||v.trigger.name!==expectedName)return null;
 const raw=v.data.scheduledAt, slot=/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00Z$/.test(raw)?raw.slice(0,-1)+'.000Z':raw;
 const slots=process.env.DOT_CANARY_SLOTS?.split(",")??[process.env.DOT_CANARY_SLOT];
 if(slots.length<1||slots.length>3||new Set(slots).size!==slots.length||!slots.includes(slot))return null;
 return {allowed:true,triggerId:v.trigger.id,scheduledAt:slot};
}
async function claim(key){
 const accessKeyId=process.env.DOT_CLAIM_ACCESS_ID,secretAccessKey=process.env.DOT_CLAIM_SECRET;
 if(!accessKeyId||!secretAccessKey)return 'unknown';
 client??=new S3Client({endpoint,region:'eu-central-1',forcePathStyle:true,maxAttempts:1,credentials:{accessKeyId,secretAccessKey},requestChecksumCalculation:'WHEN_REQUIRED',responseChecksumValidation:'WHEN_REQUIRED'});
 try{
  const r=await client.send(new PutObjectCommand({Bucket:'engie-wake-claim-probe',Key:key+'/claim.json',Body:'{"schema":1}',ContentType:'application/json',IfNoneMatch:'*'}),{abortSignal:AbortSignal.timeout(4500)});
  return r?.$metadata?.httpStatusCode===200?'won':'unknown';
 }catch(e){return e?.$metadata?.httpStatusCode===412?'duplicate':'unknown'}
}
async function transport({endpoint,auth,body}){
 const r=await fetch(endpoint,{method:'POST',redirect:'error',signal:AbortSignal.timeout(5000),
 headers:{Authorization:'Bearer '+auth,Accept:'application/vnd.github+json','Content-Type':'application/json','X-GitHub-Api-Version':'2026-03-10'},
 body:JSON.stringify({body})});
 if(r.status!==201){try{await r.body?.cancel()}catch{};return {status:r.status}}
 const reader=r.body?.getReader(); if(!reader)return {status:201};
 let bytes=0,s='';const d=new TextDecoder('utf-8',{fatal:true});
 try{for(;;){const {value,done}=await reader.read();if(done)break;bytes+=value.byteLength;if(bytes>65536)return {status:201};s+=d.decode(value,{stream:true})}}
 finally{try{await reader.cancel()}catch{}}
 const v=JSON.parse(s+d.decode());
 return {status:201,authorId:v.user?.id,commentId:v.id,body:v.body};
}
export default {async fetch(req){
 const path=new URL(req.url).pathname;
 if(req.method==='GET'&&path==='/')return respond('dot_canary_staged');
 if(req.method!=='POST'||path!=='/dot-wake')return respond('not_found',404);
 let run;try{run=createDotSender({expectedTrigger:process.env.DOT_TRIGGER_ID,authorize,claim,token:()=>process.env.DOT_GITHUB_TOKEN,transport})}
 catch{return respond('not_configured',503)}
 const state=await run(req);console.log('DOT_NEON_GITHUB '+state);
 return respond(state,state==='rejected'?401:200);
}};
