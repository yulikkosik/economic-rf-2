// Run from repo root: node reports/block0051/verify_tables.mjs
import {readFileSync} from 'node:fs';
const names=["table1.csv","table1_auxiliary.csv","table2.csv","table3.csv","table4.csv","model_candidates.csv","gaps.csv","quarantine.csv","lineage.csv","summary.json"];const files=Object.fromEntries(names.map(n=>[n,readFileSync('reports/block0051/'+n,'utf8')]));
function verify(files){
 let checks=0;const ok=(v,m)=>{if(!v)throw Error(m);checks++},near=(a,b,t=.00001,m="numeric mismatch")=>ok(a!==""&&b!==""&&Number.isFinite(+a)&&Number.isFinite(+b)&&Math.abs(+a-+b)<=t,`${m}: ${a} vs ${b}`);
 function parse(s){const rows=[];let row=[],f="",q=false;for(let i=0;i<s.length;i++){const c=s[i];if(q){if(c==='"'&&s[i+1]==='"'){f+='"';i++}else if(c==='"')q=false;else f+=c}else if(c==='"'&&!f)q=true;else if(c===","){row.push(f);f=""}else if(c==="\n"){row.push(f);rows.push(row);row=[];f=""}else f+=c}if(f||row.length){row.push(f);rows.push(row)}ok(!q,"CSV quoting");const h=rows.shift();return {h,rows:rows.map(r=>{ok(r.length===h.length,"CSV width");return Object.fromEntries(h.map((k,i)=>[k,r[i]]))})}}
 const parsed=Object.fromEntries(Object.entries(files).filter(([n])=>n.endsWith(".csv")).map(([n,v])=>[n,parse(v)]));
 const fact=parsed["table1.csv"],aux=parsed["table1_auxiliary.csv"],grid=fact.h.slice(10),summary=JSON.parse(files["summary.json"]);
 ok(grid.length===183&&grid[0]==="1991-Q1"&&grid.at(-1)==="2026-11","calendar");ok(fact.rows.length===38&&aux.rows.length===9,"catalog dimensions");
 const all=[...fact.rows,...aux.rows],sum=x=>x.reduce((s,v)=>s+v,0),mean=x=>sum(x)/x.length;
 const lin=parsed["lineage.csv"].rows,lk=new Map();for(const r of lin){const k=r.code+"|"+r.period;ok(!lk.has(k)&&r.source.startsWith("https://")&&Number.isFinite(+r.value)&&r.value!=="","unique sourced value");lk.set(k,+r.value)}
 for(const r of all){let n=0,expected=0;for(const p of grid){const allowed=r.frequency==="M"||(r.frequency==="Q"&&(p.includes("Q")||+p.slice(-2)%3===0))||(r.frequency==="Y"&&(p.endsWith("-Q4")||p.endsWith("-12")));if(allowed)expected++;if(r[p]==="")continue;n++;ok(allowed,"frequency");let v;if(p.includes("Q")){const end=+p.at(-1)*3;const m=Array.from({length:3},(_,i)=>lk.get(r.code+"|"+p.slice(0,4)+"-"+String(end-2+i).padStart(2,"0")));ok(m.every(Number.isFinite),"complete quarter");v=r.code==="BRENT"?mean(m):sum(m)}else v=lk.get(r.code+"|"+p);near(r[p],v,.00001,"fact lineage")}ok(n===+r.filled&&expected===+r.expected&&+r.confirmed===0,"coverage counts");near(r.filled_pct,100*n/expected,.00001,"coverage pct")}
 const t2=parsed["table2.csv"].rows,t3=parsed["table3.csv"].rows,t4=parsed["table4.csv"].rows,mc=parsed["model_candidates.csv"].rows;
 const groups=t4.filter(r=>r.status==="retrospective_only"),key=r=>[r.code,r.horizon_months,r.model_family,r.model].join("|");
 ok(groups.length===16,"model selection count");ok(t3.filter(r=>r.status_or_reason==="retrospective_holdout").length===288,"holdout count");ok(mc.length===64,"candidate rows");
 for(const r of t3){if(r.status_or_reason.startsWith("blocked:")){ok(r.actual===""&&r.prediction===""&&r.error_actual_minus_prediction==="","blocked error blank");continue}ok(r.target_period>r.last_training_period,"no future training");near(r.actual,lk.get(r.code+"|"+r.target_period),.00001,"holdout actual");near(r.error_actual_minus_prediction,+r.actual-+r.prediction,.000002,"residual")}
 for(const g of groups){const r=t3.filter(r=>key(r)===key(g)),e=r.map(r=>+r.error_actual_minus_prediction),abs=e.map(Math.abs),d=sum(r.map(r=>Math.abs(+r.actual)));ok(r.length===18&&+g.holdout_n===18,"holdout sample size");near(g.holdout_mae,mean(abs),.00001);near(g.holdout_rmse,Math.sqrt(mean(e.map(v=>v*v))),.00001);near(g.holdout_wape_pct,100*sum(abs)/d,.00002);near(g.holdout_bias,mean(e),.00001);
 const candidates=mc.filter(c=>c.code===g.code&&c.horizon_months===g.horizon_months&&c.family===g.model_family),selected=candidates.filter(c=>c.selected_on_validation==="true");ok(selected.length===1&&selected[0].model===g.model&&+selected[0].validation_mae<=Math.min(...candidates.map(c=>+c.validation_mae))+.000001,"selection uses validation only");
 const f=t2.filter(r=>key(r)===key(g));ok(f.length===+g.horizon_months,"forecast horizon");for(const x of f)ok(x.forecast_period>x.last_observed_period&&Number.isFinite(+x.forecast)&&x.forecast!==""&&+x.forecast>=0,"forecast timing");
 const central=g.code==="BRENT"?mean(f.map(x=>+x.forecast)):sum(f.map(x=>+x.forecast));for(const x of f)near(x.horizon_aggregate,central,.00001,"aggregate forecast");
 }
 for(const r of t2.filter(r=>r.status==="blocked"))ok(r.forecast===""&&r.horizon_aggregate==="","blocked future blank");
 for(const r of t4.filter(r=>r.status==="blocked"))ok(r.holdout_mae===""&&r.holdout_wape_pct==="","blocked metrics blank");
 ok(summary.catalog_cells===165&&summary.confirmed_cells===0&&summary.catalog_nonempty===1,"core coverage");ok(parsed["gaps.csv"].rows.length===47&&parsed["quarantine.csv"].rows.length===12,"audit rows");
 return {checks,all_passed:true,files_verified:Object.keys(files).length,method:"Independent consistency checks against saved CSV lineage, forecasts and errors; not proof of source independence or publication-date availability."}
}
console.log(JSON.stringify(verify(files),null,2));
