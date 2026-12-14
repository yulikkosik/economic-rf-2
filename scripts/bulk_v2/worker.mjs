// One bounded acquisition worker. Node 20+. Raw snapshots are quarantined, not national facts.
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
const sources={
 census:{url:'https://www.census.gov/foreign-trade/balance/c4621.html',type:'html',limit:10000000},
 brent:{url:'https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?f=M&n=PET&s=RBRTE',type:'html',limit:10000000},
 comtrade_china:{reporters:[156]},
 comtrade_india:{reporters:[699]},
 comtrade_other:{reporters:[792,392,410,398,51,417]},
 comext:{url:'https://ec.europa.eu/eurostat/api/comext/dissemination/statistics/1.0/data/DS-045409?lang=EN&freq=M&reporter=EU27_2020&partner=RU&product=TOTAL&flow=1&flow=2&indicators=VALUE_IN_EUROS&sinceTimePeriod=2022-01',type:'jsonstat',limit:10000000},
 ofac:{url:'https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.XML',type:'xml',limit:60000000},
 eu_fsf:{url:'https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList_1_1/content?token=dG9rZW4tMjAxNw',type:'xml',limit:60000000},
 levada:{url:'https://www.levada.ru/indikatory/sotsialno-ekonomicheskie-indikatory/',type:'html',limit:15000000},
 usda:{url:'https://apps.fas.usda.gov/psdonline/circulars/grain.pdf',type:'pdf',limit:20000000}
};
const ensure=(v,m)=>{if(!v)throw Error(m)};
const now=()=>new Date().toISOString();
const digest=b=>createHash('sha256').update(b).digest('hex');
function validate(type,b){
 const t=b.toString('utf8',0,Math.min(b.length,1024)).trim();
 if(type==='pdf')ensure(b.subarray(0,5).toString()==='%PDF-','not PDF');
 else if(type==='zip')ensure(b.length>4&&b[0]===80&&b[1]===75&&b[2]===3&&b[3]===4,'not ZIP');
 else if(type==='xml')ensure(/^<\?xml|^<[A-Za-z_:]/.test(t)&&!/<html|<!doctype html/i.test(t),'not XML');
 else if(type==='html')ensure(/<html|<!doctype html/i.test(t),'not HTML');
 else if(type==='jsonstat'){const j=JSON.parse(b.toString());ensure(j.class==='dataset'&&Array.isArray(j.id)&&Array.isArray(j.size)&&j.value&&Object.keys(j.value).length>0,'no JSON-stat values')}
}
function tradeRows(j,reporters,requestedPeriods){
 ensure(Array.isArray(j.data)&&j.data.length>0&&j.data.length<500,'empty/truncated Comtrade preview');
 const seen=new Set();return j.data.map(r=>{
 const period=String(r.period),reporter=Number(r.reporterCode),flow=r.flowCode;
 ensure(reporters.includes(reporter)&&Number(r.partnerCode)===643&&requestedPeriods.includes(period)&&String(r.cmdCode)==='TOTAL'&&['M','X'].includes(flow),'unexpected scope');
 ensure(r.primaryValue!==null&&r.primaryValue!==undefined&&r.primaryValue!==''&&Number.isFinite(Number(r.primaryValue))&&Number(r.primaryValue)>=0,'invalid trade value');
 const k=[period,reporter,flow].join('|');ensure(!seen.has(k),'duplicate Comtrade aggregate');seen.add(k);
 return [period,reporter,643,flow,Number(r.primaryValue),r.cifvalue??'',r.fobvalue??'',r.isReported??'',r.isAggregate??''];
 });
}
async function fetchBytes(url,limit){
 const response=await fetch(url,{redirect:'follow',signal:AbortSignal.timeout(45000),headers:{'User-Agent':'EconomicRFResearch/1.0'}});
 if(!response.ok){const e=Error('HTTP '+response.status);e.status=response.status;throw e;}ensure(new URL(response.url).protocol==='https:','non HTTPS redirect');
 const length=Number(response.headers.get('content-length'));ensure(!length||length<=limit,'declared size too large');
 const reader=response.body.getReader(),parts=[];let n=0;while(true){const {done,value}=await reader.read();if(done)break;n+=value.byteLength;if(n>limit){await reader.cancel();throw Error('size cap')}parts.push(value)}
 ensure(n>0,'empty body');return {bytes:Buffer.concat(parts),final_url:new URL(response.url).origin+new URL(response.url).pathname,content_type:response.headers.get('content-type'),retrieved:now()};
}
function csv(h,rows){return h+'\n'+rows.map(r=>r.map(v=>{const s=String(v??'');return /[,\n"\r]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s}).join(',')).join('\n')+'\n'}
async function acquire(id){
 const cfg=sources[id];ensure(cfg,'unknown job');
 const dir='bulk-output/'+id;await mkdir(dir,{recursive:true});
 const manifest={source:id,started:now(),status:'failed',admission:'raw_or_research_only',requests:[],normalized_rows:0};
 try{
 if(cfg.reporters){
 // One pilot request per calendar year 2022–2025, plus 2026 Jan–Nov, each <= 6 reporters x 12 months x 2 flows.
 const batches=['202601','202602','202603','202604','202605','202606'].map(p=>[p]);
 const all=[];for(const periods of batches){
 const q=new URLSearchParams({reporterCode:cfg.reporters.join(','),period:periods.join(','),partnerCode:'643',cmdCode:'TOTAL',flowCode:'M,X',partner2Code:'0',customsCode:'C00',motCode:'0',maxRecords:'500'});
 const url='https://comtradeapi.un.org/public/v1/preview/C/M/HS?'+q;
 try{const f=await fetchBytes(url,8000000),raw=periods[0]+'.json';await writeFile(dir+'/'+raw,f.bytes);const meta={url,final_url:f.final_url,retrieved:f.retrieved,sha256:digest(f.bytes),bytes:f.bytes.length,raw};
 try{const rows=tradeRows(JSON.parse(f.bytes.toString()),cfg.reporters,periods);all.push(...rows);manifest.requests.push({...meta,status:'parsed',rows:rows.length})}catch(e){manifest.requests.push({...meta,status:'quarantined',error:String(e)})}
 }catch(e){manifest.requests.push({url,status:'failed',error:String(e)});if(e.status===429){manifest.rate_limited=true;break}}
 await new Promise(r=>setTimeout(r,5000));
 }
 if(all.length){await writeFile(dir+'/data.csv',csv('period,reporter,partner,flow,primary_usd,cif_usd,fob_usd,is_reported,is_aggregate',all));manifest.normalized_rows=all.length;manifest.status=manifest.requests.length===batches.length&&manifest.requests.every(x=>x.status==='parsed')?'parsed':'partial'}
 }else{
 const f=await fetchBytes(cfg.url,cfg.limit),raw='raw.'+({jsonstat:'json'}[cfg.type]||cfg.type);
 await writeFile(dir+'/'+raw,f.bytes);const meta={url:cfg.url,final_url:f.final_url,retrieved:f.retrieved,sha256:digest(f.bytes),bytes:f.bytes.length,raw};
 manifest.requests.push(meta);validate(cfg.type,f.bytes);manifest.status='raw_downloaded';
 if(id==='census'||id==='brent'){
 const rows=parseSnapshot(id,f.bytes.toString('utf8'));ensure(rows.length>=(id==='census'?300:400),'unexpected historical truncation');
 await writeFile(dir+'/data.csv',csv(id==='census'?'period,us_exports_to_ru_million_usd,us_imports_from_ru_million_usd':'period,brent_usd_per_barrel',rows));manifest.normalized_rows=rows.length;manifest.status='parsed';
 }
 }
 }catch(e){manifest.error=String(e);if(manifest.status==='raw_downloaded')manifest.status='quarantined'}
 manifest.finished=now();await writeFile(dir+'/manifest.json',JSON.stringify(manifest,null,2)+'\n');console.log(JSON.stringify(manifest));if(!['parsed','partial','raw_downloaded'].includes(manifest.status))process.exitCode=1;
}
function tests(){
 const row={period:202201,reporterCode:156,partnerCode:643,flowCode:'M',cmdCode:'TOTAL',primaryValue:25};
 ensure(tradeRows({data:[row]},[156],['202201']).length===1,'positive fixture');
 for(const bad of [{data:[]},{data:[{...row,reporterCode:643}]},{data:[{...row,primaryValue:null}]},{data:[row,row]}]){
 let rejected=false;try{tradeRows(bad,[156],['202201'])}catch{rejected=true}ensure(rejected,'bad fixture admitted')
 }
 validate('zip',Buffer.from([80,75,3,4,0]));let failed=false;try{validate('zip',Buffer.from('html'))}catch{failed=true}ensure(failed,'bad ZIP admitted');
 console.log('7 fixture checks passed');
}
if(process.argv[2]==='--self-test')tests();else await acquire(process.argv[2]);
