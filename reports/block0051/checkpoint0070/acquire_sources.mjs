// Node.js 18+, run from repository root. No credentials, two public sources in parallel.
// node reports/block0051/checkpoint0070/acquire_sources.mjs --self-test
// node reports/block0051/checkpoint0070/acquire_sources.mjs
// Actual raw snapshots are new files only. Do not auto-admit into the core catalog.
import {createHash} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
function parseSnapshot(kind,html){
 const assert=(x,m)=>{if(!x)throw Error(m)};
 assert(typeof html==="string"&&html.length>0&&html.length<10000000,"invalid HTML size");
 const clean=s=>s.replace(/<[^>]*>/g," ").replace(/&nbsp;|&#160;|\u00a0/gi," ").replace(/&minus;|&#8722;|\u2212/gi,"-").replace(/\s+/g," ").trim();
 const rows=[...html.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)].map(m=>[...m[1].matchAll(/<t[dh]\b[^>]*>([\s\S]*?)<\/t[dh]>/gi)].map(x=>clean(x[1])));
 const number=s=>{assert(/^-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$/.test(s),"non-numeric cell");const n=Number(s.replace(/,/g,""));assert(Number.isFinite(n),"nonfinite");return n};
 const months=["January","February","March","April","May","June","July","August","September","October","November","December"],out=[],seen=new Set(),totals=new Map();
 const add=(p,a)=>{assert(!seen.has(p),"duplicate period "+p);assert(a.every(x=>Number.isFinite(x)&&x>=0),"invalid value");seen.add(p);out.push([p,...a])};
 if(kind==="census"){
 assert(/Trade in Goods with Russia|U\.S\. trade in goods with Russia/i.test(html),"wrong Census page");
 for(const r of rows){const m=/^([A-Za-z]+) (\d{4})$/.exec(r[0]||"");if(m&&months.includes(m[1])){assert(r.length>=4,"Census row width");const e=number(r[1]),i=number(r[2]),b=number(r[3]);assert(Math.abs(e-i-b)<=.151,"balance mismatch");add(m[2]+"-"+String(months.indexOf(m[1])+1).padStart(2,"0"),[e,i])}else if(/^TOTAL \d{4}$/i.test(r[0]||"")){const y=r[0].slice(-4);assert(!totals.has(y),"duplicate total");totals.set(y,[number(r[1]),number(r[2])])}}
 assert(out.length>0,"no Census records");
 for(const y of new Set(out.map(r=>r[0].slice(0,4)))){const a=out.filter(r=>r[0].startsWith(y+"-")).sort((a,b)=>a[0].localeCompare(b[0]));assert(totals.has(y),"missing annual total "+y);assert(a.every((r,i)=>+r[0].slice(-2)===i+1),"gap "+y);for(let j=1;j<=2;j++)assert(Math.abs(a.reduce((s,r)=>s+r[j],0)-totals.get(y)[j-1])<=.05*(a.length+1)+.001,"annual reconciliation "+y)}
 }else if(kind==="brent"){
 assert(/Europe Brent Spot Price FOB/i.test(html),"wrong EIA page");
 for(const r of rows){if(!/^\d{4}$/.test(r[0]||"")||r.length!==13)continue;const y=+r[0];if(y<1991)continue;for(let i=1;i<=12;i++){if(r[i]==="")continue;const n=number(r[i]);assert(n>0,"invalid Brent price");add(y+"-"+String(i).padStart(2,"0"),[n])}}
 assert(out.length>0,"no Brent records");
 }else throw Error("unknown source");
 out.sort((a,b)=>a[0].localeCompare(b[0]));const ord=p=>+p.slice(0,4)*12+ +p.slice(5)-1;for(let i=1;i<out.length;i++)assert(ord(out[i][0])-ord(out[i-1][0])===1,"noncontiguous periods");
 return out;
}
function testParser(parseSnapshot){
const table=(title,rows)=>`<html><title>${title}</title><table>${rows.map(r=>`<tr>${r.map(x=>`<td>${x}</td>`).join("")}</tr>`).join("")}</table></html>`;
const c=table("Trade in Goods with Russia",[["January 2026","41.3","212.9","-171.6"],["February 2026","37.8","299.6","-261.8"],["TOTAL 2026","79.1","512.5","-433.4"]]);
const b=table("Europe Brent Spot Price FOB",[[2025,"79.27","75.44","72.73","","","","","","","","",""]]);
if(JSON.stringify(parseSnapshot("census",c))!==JSON.stringify([["2026-01",41.3,212.9],["2026-02",37.8,299.6]]))throw Error("Census positive");
if(JSON.stringify(parseSnapshot("brent",b))!==JSON.stringify([["2025-01",79.27],["2025-02",75.44],["2025-03",72.73]]))throw Error("Brent positive");
const bad=[["wrong title","census",c.replace("Trade in Goods with Russia","Other country")],["wrong balance","census",c.replace("-171.6","0")],["wrong annual sum","census",c.replace("79.1","80.1")],["missing total","census",c.replace("TOTAL 2026","Unknown")],["duplicate period","census",c.replace("February 2026","January 2026")],["missing middle month","brent",b.replace("75.44","")],["invalid value","brent",b.replace("75.44","NaN")],["negative price","brent",b.replace("75.44","-75.44")]];
return {positive:2,negative:bad.map(([name,kind,s])=>{try{parseSnapshot(kind,s)}catch(e){return {name,rejected:true,error:String(e)}}throw Error("invalid input accepted "+name)})};
}
const sources={census:{url:'https://www.census.gov/foreign-trade/balance/c4621.html',header:'period,us_exports_to_ru_million_usd,us_imports_from_ru_million_usd'},brent:{url:'https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?f=M&n=PET&s=RBRTE',header:'period,brent_usd_per_barrel'}};
async function acquire(kind,config){
 const response=await fetch(config.url,{redirect:'error',signal:AbortSignal.timeout(30000),headers:{'User-Agent':'EconomicResearch/1.0 (public statistical sources)'}});
 if(!response.ok||!String(response.headers.get('content-type')).includes('html'))throw Error('HTTP or content type '+response.status);
 const reader=response.body.getReader();let parts=[],size=0;
 while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>10000000){await reader.cancel();throw Error('source exceeds size limit')}parts.push(value)}
 const bytes=Buffer.concat(parts),digest=createHash('sha256').update(bytes).digest('hex'),retrieved=new Date().toISOString(),rows=parseSnapshot(kind,bytes.toString('utf8'));
 if(kind==='census'&&(rows.length<300||rows[0][0]!=='1992-01'))throw Error('incomplete historical Census snapshot');
 if(kind==='brent'&&(rows.length<400||rows[0][0]!=='1991-01'))throw Error('incomplete historical Brent snapshot');
 const dir='reports/block0051/checkpoint0070/acquired/'+kind+'/'+digest+'/'+retrieved.replace(/[:.]/g,'-');await mkdir(dir,{recursive:true});
 await writeFile(dir+'/raw.html',bytes,{flag:'wx'});await writeFile(dir+'/data.csv',config.header+'\n'+rows.map(r=>r.join(',')).join('\n')+'\n',{flag:'wx'});
 const manifest={source:config.url,retrieved,sha256:digest,http_status:response.status,last_modified:response.headers.get('last-modified'),etag:response.headers.get('etag'),rows:rows.length,first_period:rows[0][0],last_period:rows.at(-1)[0],admission:'research_only_pending_review',original_release_vintages:'not established'};
 await writeFile(dir+'/manifest.json',JSON.stringify(manifest,null,2)+'\n',{flag:'wx'});return manifest;
}
if(process.argv.includes('--self-test'))console.log(JSON.stringify(testParser(parseSnapshot),null,2));
else {const result=await Promise.allSettled(Object.entries(sources).map(([k,v])=>acquire(k,v)));console.log(JSON.stringify(result.map((v,i)=>v.status==='fulfilled'?v:{status:'rejected',source:Object.keys(sources)[i],reason:String(v.reason)}),null,2));if(result.some(r=>r.status==='rejected'))process.exitCode=1;}
