# NEON-AUDIT-20
20.12.2026 UTC. Доті, engieaudit20 перевіряє лічильники таблиці 1 і реєстр кожні 10 хв (3-53/10 * * * *, trigger-d6fcd9a0-8c02-4cb1-8708-3cff6040e784). Без записів у V7/таблиці. Сигнал #63 7885448309 запустив Енжі 11:01:12Z, завершено 11:02:04Z. Для зовнішніх агентів потрібна окрема квитанція від Доті. Не дублювати аудит.

2026-12-20T11:03:02.215Z AUDIT20 {"id":"A-Q4c8aNpUARBr8hxuW_UjY4A3CmcZ3JShSEhSHkcUA","sha":"b53bacaa5aa6c6db363efaa02b74dfaade546b16","filled":387,"confirmed":33,"expected":6230,"errors":[],"approved":0}

2026-12-20T11:02:17.656Z AUDIT20 {"id":"dmW7v-5kE2jjkrs2bKk_m2xqV1chNZYK75nBxUPSlso","sha":"b53bacaa5aa6c6db363efaa02b74dfaade546b16","filled":387,"confirmed":33,"expected":6230,"errors":[],"approved":0}

```js
async function get(url){
 const r=await fetch(url,{headers:{'User-Agent':'engie-audit'},signal:AbortSignal.timeout(15000)})
 if(!r.ok)throw Error('HTTP '+r.status+' '+url.split('/').pop())
 return r.text()
}
async function audit(){
 const sha=JSON.parse(await get('https://api.github.com/repos/yulikkosik/economic-rf-2/commits/engie-chat-sync')).sha
 if(!/^[a-f0-9]{40}$/.test(sha))throw Error('ref')
 const [csv,queue]=await Promise.all(['reports/block0051/table1.csv','data/admission_queue/registry.json'].map(p=>get('https://raw.githubusercontent.com/yulikkosik/economic-rf-2/'+sha+'/'+p)))
 const rows=csv.trimEnd().split(/\r?\n/).map(l=>l.replace(/"(?:[^"]|"")*"/g,s=>s.replaceAll(',',' ')).split(','))
 const header=rows.shift()
 if(header[7]!=='filled'||rows.length!==38)throw Error('schema')
 let filled=0,confirmed=0,expected=0,errors=[]
 for(const r of rows){
 const count=r.slice(10).filter(x=>x.trim()&&x!=='""').length
 if(count!==+r[7]||+r[9]>count||count>+r[6]||r.length!==header.length)errors.push(r[0])
 filled+=count;confirmed+=+r[9];expected+=+r[6]
 }
 const {approved}=JSON.parse(queue)
 if(!Array.isArray(approved))throw Error('queue')
 return {sha,filled,confirmed,expected,errors,approved:approved.length}
}
export default {async fetch(req){
 console.log('AUDIT20 received '+req.method);const id=req.headers.get('x-neon-trigger-invocation-id')
 if(!id||req.method!=='POST')return new Response(null,{status:401})
 const b=await req.json()
 if(b.invocation_id!==id||b.trigger?.type!=='schedule')return new Response(null,{status:403})
 try{console.log('AUDIT20 '+JSON.stringify({id,...await audit()}));return new Response('ok')}
 catch(e){console.error('AUDIT20 '+e.message);return new Response('failed',{status:500})}
}}
```
