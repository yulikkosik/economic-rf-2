// Execute from repository root: node reports/block0051/verify_household_energy_0069.mjs
import {execFileSync} from 'node:child_process';
const pins={
  "table1.csv": "a4bab2528016020423e1aff10dd434ddd8acf1f1",
  "table1_independent.csv": "3a5529823c74578b32860488179dbd40a24919bb",
  "table1_auxiliary.csv": "5e0c8146c4af4175dbcfe4f4953e86aabab0e421",
  "table2.csv": "78f15a1c8e05d9e554bee2e0e5e1f761b7c5c46b",
  "table3.csv": "76d41c15443cf4507576097f63f3c0edf89a581b",
  "table4.csv": "5363346e1373e8e7ae238e333043090ede23e099",
  "gaps.csv": "43c116724c23868c075253b937b202bab0e981d0",
  "forecast_admission.csv": "955d3941b83a83f02fa2a2b8a63f21947b33b712",
  "new_lineage.csv": "c362086dd2454ba5f90fe17059706a190544ef59",
  "survey_sampling.csv": "0bc2bee1ecc8283c157243d777153c5868864d35",
  "new_series_coverage.csv": "6fc95cf7ad6a5ba46105e47c9d2640ccf6068144",
  "survey_model_candidates.csv": "a66f6614cf1a276749ecda111f5b9a4a16028eef",
  "survey_forecast_summary.csv": "2e827ac0678ed291eaf1abfd3e6248fa9340bc62",
  "summary.json": "0ffb8eb85bb0397425374f325d697577f24afc95",
  "input:levada_social_1994_2026.csv": "2404a8ecced46b22ff29061821cfe575edb1a01c",
  "input:crea_fossil_report_snapshots_2025_2026.csv": "0f667757bce13ddf1263b91faff5e040ccf3a283",
  "input:table1.csv": "a4bab2528016020423e1aff10dd434ddd8acf1f1",
  "input:table1_independent.csv": "3a5529823c74578b32860488179dbd40a24919bb"
};
const files={},raw={};for(const [n,s] of Object.entries(pins)){const v=execFileSync('git',['cat-file','blob',s],{encoding:'utf8'});if(n.startsWith('input:'))raw[n.slice(6)]=v;else files[n]=v;}
function verify(files,raw){
let checks=0;const ok=(v,m)=>{if(!v)throw Error(m);checks++},near=(a,b,t=.00001)=>ok(a!==""&&b!==""&&Number.isFinite(+a)&&Math.abs(+a-+b)<=t,"numeric mismatch"),sum=a=>a.reduce((s,v)=>s+v,0),mean=a=>sum(a)/a.length;
function parse(s){let rows=[],row=[],f="",q=false;for(let i=0;i<s.length;i++){const c=s[i];if(q){if(c==='"'&&s[i+1]==='"'){f+='"';i++}else if(c==='"')q=false;else f+=c}else if(c==='"'&&!f)q=true;else if(c===","){row.push(f);f=""}else if(c==="\n"){row.push(f);rows.push(row);row=[];f=""}else f+=c}if(f||row.length){row.push(f);rows.push(row)}ok(!q,"CSV quote");const h=rows.shift();return {h,rows:rows.map(r=>{ok(r.length===h.length,"CSV width");return Object.fromEntries(h.map((k,i)=>[k,r[i]]))})}}
const p=Object.fromEntries(Object.entries(files).filter(([n])=>n.endsWith(".csv")).map(([n,v])=>[n,parse(v)])),r=n=>p[n].rows;
ok(files["table1.csv"]===raw["table1.csv"]&&files["table1_independent.csv"]===raw["table1_independent.csv"],"core tables immutable");
const lev=parse(raw["levada_social_1994_2026.csv"]).rows,energy=parse(raw["crea_fossil_report_snapshots_2025_2026.csv"]).rows,source=new Map();
for(const [c,k] of [["LEVADA_FAMILY","family_index"],["LEVADA_COUNTRY","country_index"],["LEVADA_EXPECTATIONS","expectations_index"],["LEVADA_SOCIAL","social_index"]])for(const x of lev)source.set(c+"|"+x.period,+x[k]);
for(const x of energy.filter(r=>r.quality==="reported"))source.set("CREA_FOSSIL_EXPORT_RATE|"+x.period,+x.eur_million_per_day);
ok(source.size===744,"source count");const lin=r("new_lineage.csv"),keys=new Set();
for(const x of lin){const k=x.code+"|"+x.period;ok(!keys.has(k)&&source.has(k),"lineage unique and present");keys.add(k);near(x.value,source.get(k))}
ok(keys.size===source.size,"all source entries represented");
const aux=p["table1_auxiliary.csv"],grid=aux.h.slice(10),newRows=aux.rows.filter(x=>x.code.startsWith("LEVADA_")||x.code==="CREA_FOSSIL_EXPORT_RATE");ok(aux.rows.length===14&&newRows.length===5,"aux rows");
const samples=new Map(r("survey_sampling.csv").map(x=>[x.code+"|"+x.period,x]));let cells=0;
for(const x of newRows){let n=0;for(const k of grid){let vals;if(k.includes("Q")){const y=k.slice(0,4),m=+k.at(-1)*3;vals=[m-2,m-1,m].map(i=>source.get(x.code+"|"+y+"-"+String(i).padStart(2,"0"))).filter(Number.isFinite)}else{const v=source.get(x.code+"|"+k);vals=Number.isFinite(v)?[v]:[]}if(!vals.length){ok(x[k]==="","missing value not imputed");continue}near(x[k],mean(vals));const s=samples.get(x.code+"|"+k);ok(s&&+s.observed_waves===vals.length,"sampling count");n++}ok(n===+x.filled&&+x.confirmed===0,"coverage count");cells+=n}
ok(cells===552&&samples.size===cells,"new cells");
const hold=r("table3.csv").filter(x=>x.status_or_reason==="retrospective_holdout_survey"),models=r("table4.csv").filter(x=>x.status==="retrospective_survey_only"),f=r("table2.csv").filter(x=>x.status==="retrospective_survey_demo"),c=r("survey_model_candidates.csv");ok(hold.length===72&&models.length===8&&f.length===24&&c.length===24,"model dimensions");
const key=x=>[x.code,x.model_family,x.model].join("|");
for(const x of hold){ok(x.last_training_period<x.target_period,"no future training");near(x.actual,source.get(x.code+"|"+x.target_period));near(x.error_actual_minus_prediction,+x.actual-+x.prediction,.000002)}
for(const x of models){const v=hold.filter(y=>key(y)===key(x)),err=v.map(y=>+y.error_actual_minus_prediction),abs=err.map(Math.abs);ok(v.length===9,"holdout size");near(x.holdout_mae,mean(abs));near(x.holdout_rmse,Math.sqrt(mean(err.map(v=>v*v))));near(x.holdout_wape_pct,100*sum(abs)/sum(v.map(z=>+z.actual)));near(x.holdout_bias,mean(err));const group=c.filter(y=>y.code===x.code&&y.family===x.model_family),chosen=group.filter(y=>y.selected_on_validation==="true");ok(chosen.length===1&&chosen[0].model===x.model&&+chosen[0].validation_mae<=Math.min(...group.map(y=>+y.validation_mae))+.000001,"validation selection");const future=f.filter(y=>key(y)===key(x));ok(future.map(y=>y.forecast_period).join(",")==="2027-01,2027-03,2027-05","survey forecast dates");for(const y of future)near(y.horizon_aggregate,mean(future.map(z=>+z.forecast)))}
ok(r("forecast_admission.csv").length===24&&r("forecast_admission.csv").every(x=>x.production_status.startsWith("BLOCKED_")),"no production promotion");const s=JSON.parse(files["summary.json"]);ok(s.core_independent_cells===0&&s.auxiliary_cells===1194&&s.new_auxiliary_cells===cells,"summary");return {checks,all_passed:true,outputs_verified:Object.keys(files).length,source_observations:source.size,new_auxiliary_cells:cells,survey_holdout_rows:hold.length};
}
console.log(JSON.stringify(verify(files,raw),null,2));
