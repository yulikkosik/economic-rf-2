import {execFileSync} from 'node:child_process';
import {writeFileSync} from 'node:fs';
const pins={
  "reports/block0051/checkpoint0073/table1_auxiliary.csv": "44e1bf4095c2ff1453581ce558f4fc1066985a7d",
  "data/bulk_expansion/runs/49282547203-2/total/data.csv": "c74631d4744a0d808e620411381185f882931d9a",
  "data/bulk_expansion/runs/49282547203-2/crude/data.csv": "f986ed815ecb9a60db51b2ff1d731aa3b40fa49b",
  "data/bulk_expansion/runs/49282547203-2/refined/data.csv": "43da58c01a7293b314ccdbfb73079ee31d477bec",
  "data/bulk_expansion/runs/49282547203-2/coal/data.csv": "a6373c62ed143f2f654e9f54010ed4820492aa25",
  "data/bulk_expansion/runs/49282547203-2/lng/data.csv": "bf7f55898935fcee69adb925241651a08fc02246",
  "data/bulk_expansion/runs/49282547203-2/pipe/data.csv": "9e7b29c81f36403ab708522b8049d5bd116ad983",
  "data/bulk_expansion/runs/49282547203-2/machinery/data.csv": "656ffc9908bf9d794c6da0ab46a90362fa70b775",
  "data/bulk_expansion/runs/49282547203-2/ntl2012/data.csv": "7746ae9462469dc166fca11862e7dcb101ba6e73",
  "data/bulk_expansion/runs/49282547203-2/ntl2020/data.csv": "ba5d33e5fa1f695e56436e981778d0d278a8221b",
  "data/bulk_expansion/runs/49282547203-2/ntl2025/data.csv": "0e02514e681249a6f4b38ca28ff9bb11fc26e80e"
};
const paths=Object.keys(pins),names=["total","crude","refined","coal","lng","pipe","machinery","ntl2012","ntl2020","ntl2025"];
const inputs=Object.fromEntries(paths.map(p=>[p,execFileSync('git',['cat-file','blob',pins[p]],{encoding:'utf8',maxBuffer:10*1024*1024})]));
function build(inputs,paths,names){
 let checks=0;const ok=(v,m)=>{if(!v)throw Error(m);checks++},sum=a=>a.reduce((s,v)=>s+v,0),mean=a=>sum(a)/a.length,rd=v=>+v.toFixed(8);
 function parse(s){let rows=[],r=[],f="",q=false;for(let i=0;i<s.length;i++){let c=s[i];if(q){if(c==='"'&&s[i+1]==='"'){f+='"';i++}else if(c==='"')q=false;else f+=c}else if(c==='"'&&!f)q=true;else if(c===","){r.push(f);f=""}else if(c==="\n"){r.push(f.replace(/\r$/,""));rows.push(r);r=[];f=""}else f+=c}if(f||r.length){r.push(f.replace(/\r$/,""));rows.push(r)}ok(!q,"quote");const h=rows.shift();for(const r of rows)ok(r.length===h.length,"width");return {h,rows}}
 const csv=(h,rs)=>[h,...rs].map(r=>{ok(r.length===h.length,"output width");return r.map(v=>{v=String(v??"");return /[",\r\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v}).join(",")}).join("\n")+"\n";
 const aux=parse(inputs[paths[0]]),grid=aux.h.slice(10),series=new Map(),lineage=[],coverage=[],regional=[];
 ok(grid.length===183&&aux.rows.length===28,"prior layout");
 const labels={total:"Усі товари",crude:"Сира нафта",refined:"Нафтопродукти",coal:"Кам’яне вугілля",lng:"Скраплений природний газ",pipe:"Газ у газоподібному стані",machinery:"Машини та механічне обладнання (84)"};
 function add(code,label,geo,unit,p,v,source,kind,agg){
  ok(/^\d{4}-(0[1-9]|1[0-2])$/.test(p)&&Number.isFinite(v),"period/value");let s=series.get(code);if(!s){s={code,label,geo,unit,source,kind,agg,values:new Map()};series.set(code,s)}ok(!s.values.has(p),"unique");s.values.set(p,v);
 }
 let tradeRows=0;
 for(let i=0;i<7;i++){const n=names[i],p=paths[i+1],f=parse(inputs[p]);for(const [period,product,flow,indicator,value] of f.rows){ok(["1","2"].includes(flow)&&["VALUE_IN_EUROS","QUANTITY_IN_100KG"].includes(indicator)&&value!==""&&+value>=0,"trade scope");let isValue=indicator==="VALUE_IN_EUROS",dir=flow==="1"?"експорт РФ до ЄС":"імпорт РФ з ЄС",code=n==="total"?(flow==="1"?"EU_RU_EXPORT_MIRROR_EUR":"EU_RU_IMPORT_MIRROR_EUR"):`EU_${n.toUpperCase()}_${flow}_${isValue?"EUR":"T"}`;add(code,`${labels[n]}: ${dir}`,"ЄС-27",isValue?"млн євро":"т",period,+value/(isValue?1e6:10),p,"partner_customs_snapshot_EU_side_valuation","sum");tradeRows++}}
 ok(tradeRows===6176,"trade rows");
 // Fixed historical administrative-code panel, no built-up mask; unknown-name unit excluded.
 let reference=null;const monthGroups=new Map();let rawNtl=0;
 for(let i=7;i<10;i++){const p=paths[i+1],f=parse(inputs[p]),h=f.h,idx=k=>{const j=h.indexOf(k);ok(j>=0,"column "+k);return j};const c=idx("ISO_A3"),id=idx("ADM2CD_c"),name=idx("NAM_1"),date=idx("date"),v=idx("ntl_nogf_10km_mean"),q=idx("ntl_quality_prop_0_good"),na=idx("ntl_quality_prop_na");
 for(const r of f.rows){rawNtl++;ok(r[c]==="RUS"&&r[id].startsWith("RUS")&&r[date].startsWith(names[i].slice(3)),"NTL scope");const p=r[date].slice(0,7),g=monthGroups.get(p)||new Map();ok(!g.has(r[id]),"unique regional month");g.set(r[id],{name:r[name],v:r[v]==="NA"||r[v]===""?null:Number(r[v]),q:r[q]==="NA"||r[q]===""?null:Number(r[q]),na:r[na]==="NA"||r[na]===""?null:Number(r[na])});monthGroups.set(p,g)}
 }
 ok(rawNtl===3240&&monthGroups.size===36,"regional counts");
 const fixed=new Set();for(const [p,g] of monthGroups){ok(g.size===90,"monthly regions");const ids=[...g.keys()].filter(k=>g.get(k).name!=="Name Unknown").sort();ok(ids.length===89,"known geography");if(!reference)reference=ids.join("|");ok(ids.join("|")===reference,"same geographic codes");for(const id of ids)fixed.add(id);const rows=ids.map(id=>g.get(id)),valid=rows.filter(r=>Number.isFinite(r.v)),q=rows.filter(r=>Number.isFinite(r.q)),na=rows.filter(r=>Number.isFinite(r.na));regional.push([p,90,89,valid.length,valid.length===89?rd(mean(valid.map(r=>r.v))):"",q.length===89?rd(mean(q.map(r=>r.q))):"",na.length===89?rd(mean(na.map(r=>r.na))):"","equal weight historical administrative codes; no built-up or area weighting"]);
 if(valid.length===89)add("NTL_REGION_MEAN_NOFLARE10","Середнє регіональних яскравостей нічного світла поза зонами факелів","89 історичних адміністративних одиниць РФ","одиниця яскравості джерела",p,mean(valid.map(r=>r.v)),"NASA Black Marble / World Bank ADM2, see monthly source CSV","auxiliary_satellite_not_fixed_builtup_mask","mean");
 }
 const replaced=new Set(["EU_RU_EXPORT_MIRROR_EUR","EU_RU_IMPORT_MIRROR_EUR"]);const oldRows=aux.rows.filter(r=>!replaced.has(r[0]));let overlap=0,changed=0;
 for(const s of series.values()){const c=new Map();for(const p of grid){if(p.includes("Q")){const y=p.slice(0,4),q=+p.at(-1),vals=[1,2,3].map(i=>s.values.get(y+"-"+String(3*(q-1)+i).padStart(2,"0")));if(vals.every(Number.isFinite))c.set(p,rd(s.agg==="sum"?sum(vals):mean(vals)))}else if(s.values.has(p))c.set(p,rd(s.values.get(p)))}
 if(replaced.has(s.code)){const old=aux.rows.find(r=>r[0]===s.code);for(let i=0;i<grid.length;i++)if(old[i+10]!==""){ok(c.has(grid[i]),"no lost existing EU month");overlap++;if(Math.abs(+old[i+10]-c.get(grid[i]))>1e-7)changed++}}
 for(const [p,v] of s.values)lineage.push([s.code,p,rd(v),s.unit,s.source,s.kind]);
 oldRows.push([s.code,s.label,s.geo,s.unit,"M",s.kind,183,c.size,rd(100*c.size/183),0,...grid.map(p=>c.get(p)??"")]);coverage.push([s.code,s.values.size,c.size,[...s.values.keys()].sort()[0],[...s.values.keys()].sort().at(-1),s.kind]);
 }
 ok(overlap===114,"prior EU observations");const all=oldRows.reduce((s,r)=>s+ +r[7],0);
 const summary={checks,raw_trade_rows:tradeRows,raw_satellite_region_month_rows:rawNtl,trade_plus_satellite_rows:tradeRows+rawNtl,regional_months:36,fixed_named_units:fixed.size,ntl_valid_months:series.get("NTL_REGION_MEAN_NOFLARE10")?.values.size??0,previous_source_series:28,previous_source_cells:1378,updated_source_series:oldRows.length,updated_source_cells:all,net_new_source_cells:all-1378,eu_overlapping_month_values:overlap,eu_revisions_changed:changed,core_research_cells:149,core_independent_cells:0};
 const out={"table1_auxiliary_expanded.csv":csv(aux.h,oldRows),"expansion_lineage.csv":csv(["code","period","value","unit","source","status"],lineage),"expansion_coverage.csv":csv(["code","raw_months","panel_cells","first","last","status"],coverage),"nightlight_quality.csv":csv(["period","regions_total","named_regions","finite_radiance_regions","equal_region_mean_no_flare_10km","mean_quality_good_fraction","mean_quality_na_fraction","scope"],regional.sort((a,b)=>a[0].localeCompare(b[0])))};
 summary.checks=checks;out["expansion_summary.json"]=JSON.stringify(summary,null,2)+"\n";return out;
}
for(const [n,v] of Object.entries(build(inputs,paths,names)))writeFileSync('reports/block0051/checkpoint0073/'+n,v);
