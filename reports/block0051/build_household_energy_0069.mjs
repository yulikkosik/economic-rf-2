// Node 18+, Git, run from repository root. Reproduce checkpoint0069 independently of older checkpoint.
import {execFileSync} from 'node:child_process';
import {writeFileSync,mkdirSync} from 'node:fs';
const pins={
  "levada_social_1994_2026.csv": "2404a8ecced46b22ff29061821cfe575edb1a01c",
  "crea_fossil_report_snapshots_2025_2026.csv": "0f667757bce13ddf1263b91faff5e040ccf3a283",
  "table1.csv": "a4bab2528016020423e1aff10dd434ddd8acf1f1",
  "table1_independent.csv": "3a5529823c74578b32860488179dbd40a24919bb",
  "table1_auxiliary.csv": "8fa18b7e1b1cb49ae340930b667ae92cd5cff384",
  "table2.csv": "432f7c1f67c73f6fca25f10e168380604c37a5ca",
  "table3.csv": "e5739a15e1e8bb9aa31349d30fdece2ac2092b24",
  "table4.csv": "c4093d76d707f71ccf51f4bc0658b75f667b7ff9",
  "gaps.csv": "189b4c6650787f50e6cc43f4bfa844130ea7eb86",
  "forecast_admission.csv": "6d0a24cb0cd456bc1f720f42936c09bcbfa938d5"
};
const inputs=Object.fromEntries(Object.entries(pins).map(([n,s])=>[n,execFileSync('git',['cat-file','blob',s],{encoding:'utf8'})]));
function build(inputs){
let tests=0;const ok=(v,m)=>{if(!v)throw Error(m);tests++},sum=a=>a.reduce((s,x)=>s+x,0),mean=a=>sum(a)/a.length,rd=(x,d=6)=>+x.toFixed(d);
function parse(s){const rows=[];let row=[],f="",q=false;for(let i=0;i<s.length;i++){const c=s[i];if(q){if(c==='"'&&s[i+1]==='"'){f+='"';i++}else if(c==='"')q=false;else f+=c}else if(c==='"'&&!f)q=true;else if(c===","){row.push(f);f=""}else if(c==="\n"){row.push(f);rows.push(row);row=[];f=""}else f+=c}if(f||row.length){row.push(f);rows.push(row)}ok(!q,"unclosed quote");const h=rows.shift();return {h,rows:rows.map(r=>{ok(r.length===h.length,"CSV width");return r})}}
const csv=(h,rows)=>[h,...rows].map(r=>{ok(r.length===h.length,"output width");return r.map(v=>{v=String(v??"");return /[",\n\r]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v}).join(",")}).join("\n")+"\n";
const parsed=Object.fromEntries(Object.entries(inputs).map(([n,s])=>[n,parse(s)]));
const get=n=>parsed[n],obj=n=>get(n).rows.map(r=>Object.fromEntries(get(n).h.map((k,i)=>[k,r[i]])));
const lev=obj("levada_social_1994_2026.csv"),energy=obj("crea_fossil_report_snapshots_2025_2026.csv");
const aux=get("table1_auxiliary.csv"),grid=aux.h.slice(10),t2=get("table2.csv"),t3=get("table3.csv"),t4=get("table4.csv"),gaps=get("gaps.csv"),gate=get("forecast_admission.csv");
ok(grid.length===183&&grid[0]==="1991-Q1"&&grid.at(-1)==="2026-11","calendar");
ok(lev.length===184&&new Set(lev.map(r=>r.period)).size===184,"unique survey observations");
ok(lev[0].period==="1994-03"&&lev.at(-1).period==="2026-11","survey endpoints");
const ord=p=>+p.slice(0,4)*12+ +p.slice(-2)-1,period=o=>`${Math.floor(o/12)}-${String(o%12+1).padStart(2,"0")}`,next=(p,n)=>period(ord(p)+n);
for(let i=1;i<lev.length;i++)ok(ord(lev[i].period)>ord(lev[i-1].period),"survey chronology");
const series=[
["LEVADA_FAMILY","Індекс сім'ї","family_index"],["LEVADA_COUNTRY","Індекс оцінки країни","country_index"],["LEVADA_EXPECTATIONS","Індекс очікувань","expectations_index"],["LEVADA_SOCIAL","Індекс соціальних настроїв","social_index"]
].map(([code,label,key])=>({code,label,geo:"РФ, опитування",unit:"індекс, пунктів",source:lev[0].source,kind:"survey_observed_waves_not_actual_income",values:new Map(lev.map(r=>{ok(r[key]!==""&&Number.isFinite(+r[key])&&+r[key]>=0&&+r[key]<=200,"survey bound");return [r.period,+r[key]]})),forecast:true}));
ok(energy.length===12&&new Set(energy.map(r=>r.period)).size===12,"energy snapshots");
const validEnergy=energy.filter(r=>r.quality==="reported");
ok(validEnergy.length===8&&energy.filter(r=>r.quality.startsWith("superseded")).length===3,"energy gate");
series.push({code:"CREA_FOSSIL_EXPORT_RATE",label:"Оцінка виручки від експорту викопного палива",geo:"РФ, усі покупці",unit:"млн євро/добу",source:"https://energyandcleanair.org/financing-putins-war/",kind:"shipment_price_estimates_report_vintages",values:new Map(validEnergy.map(r=>[r.period,+r.eur_million_per_day])),forecast:false});
let coverage=0;const newLineage=[],sampling=[],summaryRows=[];
for(const s of series){const cells=new Map();for(const p of grid){if(p.includes("Q")){const q=+p.at(-1),y=p.slice(0,4),vals=[1,2,3].map(i=>`${y}-${String((q-1)*3+i).padStart(2,"0")}`).filter(m=>s.values.has(m)).map(m=>s.values.get(m));if(vals.length){ok(s.forecast,"unexpected energy historical quarter");cells.set(p,rd(mean(vals)));sampling.push([s.code,p,vals.length,3,"mean_of_observed_survey_waves_not_full_quarter"])}}
else if(s.values.has(p)){cells.set(p,s.values.get(p));sampling.push([s.code,p,1,1,"observed_month_only"])}}
coverage+=cells.size;summaryRows.push([s.code,s.values.size,cells.size,grid.length-cells.size,s.kind]);
aux.rows.push([s.code,s.label,s.geo,s.unit,"M",s.kind,183,cells.size,rd(100*cells.size/183),0,...grid.map(p=>cells.get(p)??"")]);
gaps.rows.push([s.code,"auxiliary",s.geo,"M",183,cells.size,183-cells.size,s.kind,grid.filter(p=>!cells.has(p)).join(";"),s.source]);
for(const [p,v] of s.values)newLineage.push([s.code,p,v,s.unit,s.forecast?s.source:energy.find(r=>r.period===p).source,s.kind,"2026-12-14","original publication dates not established; current snapshot"]);
}
const defs=[["academic","last"],["academic","mean3"],["academic","seasonal6"],["academic","ar1"],["experimental","median3"],["experimental","damped_trend"]];
function predict(x,m){ok(x.length>=12,"short training");let f;if(m==="last")f=Array(3).fill(x.at(-1));else if(m==="mean3")f=Array(3).fill(mean(x.slice(-3)));else if(m==="seasonal6")f=x.slice(-6,-3);else if(m==="median3")f=Array(3).fill(x.slice(-3).sort((a,b)=>a-b)[1]);else if(m==="damped_trend"){const level=mean(x.slice(-3)),slope=(level-mean(x.slice(-6,-3)))/3;f=Array.from({length:3},(_,i)=>level+slope*sum(Array.from({length:i+1},(_,k)=>.8**(k+1))))}else if(m==="ar1"){let u=x.slice(0,-1),v=x.slice(1),mu=mean(u),mv=mean(v),den=sum(u.map(a=>(a-mu)**2)),phi=den?Math.max(-.98,Math.min(.98,sum(u.map((a,i)=>(a-mu)*(v[i]-mv)))/den)):0;let y=x.at(-1);f=Array.from({length:3},()=>y=mv-phi*mu+phi*y)}else throw Error("method");
ok(f.length===3&&f.every(Number.isFinite),"model outputs");return f.map(v=>Math.max(0,Math.min(200,v)))}
function evaluate(s,starts,m){return starts.flatMap(start=>{let train=[];for(let p=next(start,-2);p>="2021-01"&&s.values.has(p);p=next(p,-2))train.unshift(s.values.get(p));const f=predict(train,m);return f.map((v,i)=>{const target=next(start,i*2);ok(s.values.has(target)&&next(start,-2)<target,"holdout dates");return {origin:next(start,-2),target,actual:s.values.get(target),pred:v}})})}
const metric=a=>{const e=a.map(r=>r.actual-r.pred),abs=e.map(Math.abs);return {n:a.length,mae:mean(abs),rmse:Math.sqrt(mean(e.map(v=>v*v))),wape:100*sum(abs)/sum(a.map(r=>r.actual)),bias:mean(e)}};
const validation=["2024-01","2024-07"],holdout=["2025-01","2025-07","2026-01"],candidates=[],forecastCount=[];
function blocked(s,h,why){t2.rows.push([s.code,"auxiliary",s.geo,s.unit,h,"","","","","","","","blocked",why]);t3.rows.push([s.code,"auxiliary",s.geo,s.unit,h,"","","","","","","","blocked: "+why]);t4.rows.push([s.code,"auxiliary",s.geo,s.unit,h,"","","","","","","","","","blocked",why,"no causal attribution"])}
for(const s of series){blocked(s,3,s.forecast?"bimonthly survey cannot support exact 3-month endpoint without interpolation":"insufficient consistent uncorrected history");
if(!s.forecast){blocked(s,6,"insufficient consistent uncorrected history");continue}
for(let p="2021-01";p<="2026-11";p=next(p,2))ok(s.values.has(p),"regular survey schedule since 2021");
const results=defs.map(([family,m])=>({family,m,v:metric(evaluate(s,validation,m)),h:evaluate(s,holdout,m)}));for(const r of results){r.hm=metric(r.h);ok(r.v.n===6&&r.hm.n===9,"split size")}
for(const family of ["academic","experimental"]){const group=results.filter(r=>r.family===family).sort((a,b)=>a.v.mae-b.v.mae||a.m.localeCompare(b.m)),w=group[0];for(const r of group)candidates.push([s.code,6,family,r.m,r===w,r.v.n,rd(r.v.mae),r.hm.n,rd(r.hm.mae),rd(r.hm.rmse),rd(r.hm.wape),rd(r.hm.bias)]);
const latest="2026-11",train=[];for(let p=latest;p>="2021-01";p=next(p,-2))train.unshift(s.values.get(p));const f=predict(train,w.m),central=mean(f),errors=holdout.map(start=>mean(w.h.filter(r=>r.origin===next(start,-2)).map(r=>r.actual-r.pred))),low=Math.max(0,central+Math.min(...errors)),high=Math.min(200,central+Math.max(...errors));
for(let i=0;i<3;i++)t2.rows.push([s.code,"auxiliary",s.geo,s.unit,6,family,w.m,latest,next(latest,2*(i+1)),rd(f[i]),rd(central),`${rd(low)}..${rd(high)}`,"retrospective_survey_demo","mean of 3 observed waves; historical publication dates unknown; range not probability interval"]);
for(const r of w.h)t3.rows.push([s.code,"auxiliary",s.geo,s.unit,6,family,w.m,r.origin,r.target,r.actual,rd(r.pred),rd(r.actual-r.pred),"retrospective_holdout_survey"]);
const base=results.find(r=>r.m==="last").hm.mae,skill=base?100*(1-w.hm.mae/base):null;
t4.rows.push([s.code,"auxiliary",s.geo,s.unit,6,family,w.m,rd(w.v.mae),9,rd(w.hm.mae),rd(w.hm.rmse),rd(w.hm.wape),rd(w.hm.bias),skill===null?"":rd(skill),"retrospective_survey_only",skill!==null&&skill<0?"worse than last observation":"not worse than last observation","not an observed income or retail spending forecast"]);
gate.rows.push([s.code,6,family,w.m,"BLOCKED_AUXILIARY_NOT_CORE",rd(w.hm.wape),"survey snapshot demonstration only"]);
forecastCount.push([s.code,family,w.m,rd(w.hm.wape,2),skill===null?"":rd(skill,2),rd(central,2)]);
}}
ok(forecastCount.length===8&&candidates.length===24,"model output count");ok(aux.rows.length===14&&get("table1.csv").rows.length===38,"aux and catalog count");
const result={"table1.csv":inputs["table1.csv"],"table1_independent.csv":inputs["table1_independent.csv"],"table1_auxiliary.csv":csv(aux.h,aux.rows),"table2.csv":csv(t2.h,t2.rows),"table3.csv":csv(t3.h,t3.rows),"table4.csv":csv(t4.h,t4.rows),"gaps.csv":csv(gaps.h,gaps.rows),"forecast_admission.csv":csv(gate.h,gate.rows),"new_lineage.csv":csv(["code","period","value","unit","source","status","snapshot_date","vintage_warning"],newLineage),"survey_sampling.csv":csv(["code","period","observed_waves","calendar_months","aggregation"],sampling),"new_series_coverage.csv":csv(["code","source_months","calendar_cells","missing_cells","status"],summaryRows),"survey_model_candidates.csv":csv(["code","horizon_months","family","model","selected_on_validation","validation_n","validation_mae","holdout_n","holdout_mae","holdout_rmse","holdout_wape_pct","holdout_bias"],candidates),"survey_forecast_summary.csv":csv(["code","family","model","holdout_wape_pct","skill_vs_last_pct","forecast_mean_of_3_waves"],forecastCount),"summary.json":JSON.stringify({checks:tests,raw_survey_waves:184,survey_values:736,energy_report_rates:12,energy_rates_admitted_auxiliary:8,new_auxiliary_cells:coverage,auxiliary_series:14,auxiliary_cells:642+coverage,core_research_cells:149,core_independent_cells:0,added_6month_survey_model_pairs:8,added_holdout_rows:72,core_production_forecasts:0,latest_survey_values:Object.fromEntries(series.filter(s=>s.forecast).map(s=>[s.code,s.values.get("2026-11")])),energy_november_eur_m_per_day:689,energy_november_eur_bn:20.67,limitations:"survey quarterly averages use only observed waves; 3-month forecast blocked; CREA conflicting/superseded report values excluded; no real-time historical vintages"},null,2)+"\n"};
return result;
}
const out=build(inputs);mkdirSync('reports/block0051/checkpoint0069/',{recursive:true});for(const [n,v] of Object.entries(out))writeFileSync('reports/block0051/checkpoint0069/'+n,v);
