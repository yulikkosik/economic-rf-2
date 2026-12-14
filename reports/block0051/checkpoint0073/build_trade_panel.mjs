import {execFileSync} from 'node:child_process';
import {mkdirSync,writeFileSync} from 'node:fs';
const pins={
  "data/bulk_ingest/runs/49280563583-1/comext/data.csv": "6d25a343eb67d7076bcb41e71735bfd6cb692b9c",
  "data/bulk_ingest/runs/49280563583-1/comtrade_india/data.csv": "6b5aa358dde89e8864bf967345e8a8a1a213fd4e",
  "data/bulk_ingest/runs/49280563583-1/comtrade_other/data.csv": "10ca9d7161ade831aa11074958e84c02109c5173",
  "reports/block0051/checkpoint0069/table1_auxiliary.csv": "5e0c8146c4af4175dbcfe4f4953e86aabab0e421",
  "reports/block0051/checkpoint0069/table1.csv": "a4bab2528016020423e1aff10dd434ddd8acf1f1",
  "reports/block0051/checkpoint0069/table1_independent.csv": "3a5529823c74578b32860488179dbd40a24919bb"
};
const paths=Object.keys(pins);const inputs=Object.fromEntries(paths.map(p=>[p,execFileSync('git',['cat-file','blob',pins[p]],{encoding:'utf8'})]));
function build(inputs,paths){
const parse=s=>{let out=[],r=[],f="",q=false;for(let i=0;i<s.length;i++){const c=s[i];if(q){if(c==='"'&&s[i+1]==='"'){f+='"';i++}else if(c==='"')q=false;else f+=c}else if(c==='"'&&!f)q=true;else if(c===","){r.push(f);f=""}else if(c==="\n"){r.push(f.replace(/\r$/,""));out.push(r);r=[];f=""}else f+=c}if(f||r.length){r.push(f.replace(/\r$/,""));out.push(r)}if(q)throw Error("quote");const h=out.shift();if(out.some(r=>r.length!==h.length))throw Error("width");return {h,rows:out}};
const csv=(h,rs)=>[h,...rs].map(r=>r.map(v=>{v=String(v??"");return /[",\n\r]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v}).join(",")).join("\n")+"\n";
const files=paths.map(p=>parse(inputs[p])),aux=files[3],grid=aux.h.slice(10),out=[],lineage=[],stats=[];let checks=0;const ok=(v,m)=>{if(!v)throw Error(m);checks++};
ok(grid.length===183&&aux.rows.length===14,"old layout");const series=new Map();
function add(code,label,geo,unit,period,value,status,source){
ok(grid.includes(period)&&Number.isFinite(value)&&value>=0,"valid observation");
let s=series.get(code);if(!s){s={code,label,geo,unit,status,values:new Map()};series.set(code,s)}
ok(!s.values.has(period),"duplicate");s.values.set(period,value);lineage.push([code,period,value,unit,status,source]);
}
for(const [p,flow,v] of files[0].rows){ok(["1","2"].includes(flow),"flow");add(flow==="1"?"EU_RU_EXPORT_MIRROR_EUR":"EU_RU_IMPORT_MIRROR_EUR",flow==="1"?"Дзеркальний експорт РФ до ЄС":"Дзеркальний імпорт РФ з ЄС","ЄС-27","млн євро",p,+v/1e6,"partner_customs_snapshot_EU_side_valuation",paths[0])}
const geo={"51":"Вірменія","392":"Японія","398":"Казахстан","417":"Киргизстан","699":"Індія","792":"Туреччина"};
for(let i=1;i<=2;i++)for(const [p,reporter,partner,flow,v,cif,fob,rep,agg] of files[i].rows){ok(partner==="643"&&geo[reporter]&&["M","X"].includes(flow)&&rep==="false"&&agg==="true","comtrade scope");add("CT_"+reporter+"_"+flow,`${flow==="M"?"Дзеркальний експорт РФ":"Дзеркальний імпорт РФ"} — ${geo[reporter]}`,geo[reporter],"млн дол. США",p.slice(0,4)+"-"+p.slice(4),+v/1e6,"UN_aggregate_not_direct_report_pending_audit",paths[i])}
for(const s of series.values()){const n=s.values.size;out.push([s.code,s.label,s.geo,s.unit,"M",s.status,183,n,+(100*n/183).toFixed(6),0,...grid.map(p=>s.values.get(p)??"")]);stats.push([s.code,n,[...s.values.keys()].sort()[0],[...s.values.keys()].sort().at(-1),s.status]);}
ok(lineage.length===184&&series.size===14,"expected observations");
const prior=aux.rows.reduce((sum,r)=>sum+Number(r[7]),0);ok(prior===1194,"prior count");
// Keep Comtrade India alternative as a separate source series; overlapping observations not counted as unique economy facts.
return {"table1_auxiliary.csv":csv(aux.h,[...aux.rows,...out]),"trade_lineage.csv":csv(["code","period","value","unit","status","source"],lineage),"coverage.csv":csv(["code","cells","first","last","status"],stats),"summary.json":JSON.stringify({old_auxiliary_series:14,added_source_series:14,old_auxiliary_cells:1194,new_source_cells:184,all_auxiliary_source_cells:1378,all_auxiliary_source_series:28,core_research_cells:149,core_independent_cells:0,checks,warning:"Source-series cells; Comtrade India overlaps earlier source; not count as unique national facts. All Comtrade rows isReported=false. EU valuation is on EU side."},null,2)+"\n"};
}
mkdirSync('reports/block0051/checkpoint0073/',{recursive:true});for(const [n,v] of Object.entries(build(inputs,paths)))writeFileSync('reports/block0051/checkpoint0073/'+n,v);
