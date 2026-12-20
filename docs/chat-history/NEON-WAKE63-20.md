# NEON-WAKE63-20
20.12.2026. engiewake63 deployment 1. Активний trigger-deb6f8cb-fc0d-48a9-9109-c768f983655c, engie-wake63-10m, 9-59/10 * * * *. Потрібен секрет GH_WAKE_TOKEN у функції, не в GitHub-коді чи коментарях. Сигнал 7885688936 був через конектор. Перевіряти окремо WAKE63 sent, ID коментаря та фактичний запуск Енжі. Не дублювати розклад.

```js
const base='https://api.github.com/repos/yulikkosik/economic-rf-2/issues/63'
export default {async fetch(req){
 const id=req.headers.get('x-neon-trigger-invocation-id')
 const reply=(s)=>{console.log('WAKE63 '+s);return new Response(s)}
 if(!id||req.method!=='POST')return new Response(null,{status:403})
 const b=await req.json(), t=Date.parse(b.data?.scheduled_at)
 if(b.invocation_id!==id||b.trigger?.name!=='engie-wake63-10m'||b.trigger.type!=='schedule'||!Number.isFinite(t)||Math.abs(Date.now()-t)>120000)return new Response(null,{status:403})
 const token=process.env.GH_WAKE_TOKEN
 if(!token)return reply('missing_token')
 const call=(path,opts={})=>fetch(base+path,{redirect:'error',signal:AbortSignal.timeout(12000),headers:{Authorization:'Bearer '+token,'User-Agent':'engie-wake63','Content-Type':'application/json'},...opts})
 try{
 const pr=await call('')
 if(!pr.ok)return reply('read_'+pr.status)
 const item=await pr.json()
 if(item.state!=='open'||!item.pull_request||item.locked)return reply('closed')
 const list=await call('/comments?per_page=100&since='+new Date(t-540000).toISOString())
 if(!list.ok)return reply('list_'+list.status)
 const rows=await list.json()
 if(rows.length>=100||rows.some(c=>['yulikkosik','github-actions[bot]'].includes(c.user.login)&&/^(DOT|ENGIE)-WAKE /.test(c.body)))return reply('duplicate')
 const body='ENGIE-WAKE NEON63 '+new Date(t).toISOString()
 const res=await call('/comments',{method:'POST',body:JSON.stringify({body})})
 if(res.status!==201)return reply('post_'+res.status)
 const c=await res.json()
 return reply(c.user.login==='yulikkosik'&&c.body===body?'sent '+c.id:'verify')
 }catch{return reply('unknown_no_retry')}
}}
```
