// Rebuild audited scoped sanctions and strict model-admission outputs from the pinned checkpoint.
// Run from repository root with Node.js 18+ and git. New source inputs require a fresh explicit review.
import {execFileSync} from 'node:child_process';
import {writeFileSync} from 'node:fs';
const pins={
  "eu_269_listing_events.csv": "51a6460bdfed7fe0e1326629770fea481395e917",
  "eu_269_active_snapshots.csv": "6cb26eff1551e2f217b2c872687d294e59ff7e46",
  "source_provenance_audit.csv": "dd5268abfcad61c32913f4973f6132fc020c8917",
  "lineage.csv": "831b5f30d24515280e64810295a863495145fb8c",
  "table1.csv": "a4bab2528016020423e1aff10dd434ddd8acf1f1",
  "table4.csv": "c4093d76d707f71ccf51f4bc0658b75f667b7ff9"
};
const inputs=Object.fromEntries(Object.entries(pins).map(([n,s])=>[n,execFileSync('git',['cat-file','blob',s],{encoding:'utf8'})]));
function build(inputs){
 const check=(v,m)=>{if(!v)throw Error(m)};
 function parse(s){const rows=[];let row=[],f="",q=false;for(let i=0;i<s.length;i++){let c=s[i];if(q){if(c==='"'&&s[i+1]==='"'){f+='"';i++}else if(c==='"')q=false;else f+=c}else if(c==='"'&&!f)q=true;else if(c===","){row.push(f);f=""}else if(c==="\n"){row.push(f);rows.push(row);row=[];f=""}else f+=c}if(f||row.length){row.push(f);rows.push(row)}check(!q,"CSV quoting");const h=rows.shift();return {h,rows:rows.map(r=>{check(r.length===h.length,"CSV width");return Object.fromEntries(h.map((k,i)=>[k,r[i]]))})}}
 const csv=(h,rs)=>[h,...rs].map(r=>r.map(v=>{v=String(v??"");return /[",\n\r]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v}).join(",")).join("\n")+"\n";
 const p=Object.fromEntries(Object.entries(inputs).map(([n,s])=>[n,parse(s)])),r=n=>p[n].rows,events=r("eu_269_listing_events.csv"),stocks=r("eu_269_active_snapshots.csv"),prov=r("source_provenance_audit.csv"),lin=r("lineage.csv"),t1=p["table1.csv"],t4=r("table4.csv");
 const integer=x=>x!==""&&Number.isSafeInteger(+x)&&+x>=0;let a=0,b=0,last="",eventsOut=[],qmap=new Map();
 for(const x of events){check(x.effective_date>=x.announcement_date&&x.effective_date>last&&integer(x.persons_added)&&integer(x.entities_added)&&x.scope==="EU_269_2014_territorial_integrity","invalid event");last=x.effective_date;a+=+x.persons_added;b+=+x.entities_added;if(x.effective_date.startsWith("2014"))check(a===+x.active_persons_reported&&b===+x.active_entities_reported,"2014 totals mismatch");else check(x.active_persons_reported===""&&x.active_entities_reported==="","unobserved active stock");const q=x.effective_date.slice(0,4)+"-Q"+Math.ceil(+x.effective_date.slice(5,7)/3),v=qmap.get(q)||[0,0,0];v[0]+=+x.persons_added;v[1]+=+x.entities_added;v[2]++;qmap.set(q,v);eventsOut.push([x.effective_date,x.persons_added,x.entities_added,+x.persons_added+ +x.entities_added,x.active_persons_reported,x.active_entities_reported,x.source_url])}
 const quarters=[...qmap].map(([q,[a,b,n]])=>[q,a,b,a+b,n,"captured_addition_events_only_not_all_EU_regimes","unknown_coverage_outside_captured_events"]);
 last="";const stockOut=stocks.map(x=>{check(x.snapshot_date>last&&integer(x.active_persons)&&integer(x.active_entities)&&x.scope==="EU_269_2014_territorial_integrity","invalid stock");last=x.snapshot_date;return [x.snapshot_date,x.active_persons,x.active_entities,+x.active_persons+ +x.active_entities,x.source_url,"dated_stock_not_period_end"]});
 const evidence=new Map(prov.filter(x=>x.source_id.startsWith("IISI_")).map(x=>[x.source_id.slice(5),x.evidence_url]));
 const gate=lin.filter(x=>x.code==="STEEL").map(x=>{const m=/Steel-Statistical-Yearbook-(2002|2003)\.pdf/i.exec(x.source);check(!m||evidence.has(m[1]),"missing source audit");return [x.code,x.period,x.value,x.unit,x.source,m?"mixed_source_known":"upstream_not_verified","blocked_from_independent_training",m?evidence.get(m[1]):""]});
 const grid=t1.h.slice(10),strict=[],admission=[];
 for(const x of t1.rows){const n=grid.filter(k=>x[k]!=="").length;check(n===+x.filled&&+x.confirmed===0&&(!n||x.code==="STEEL"),"unreviewed catalog change: explicit source decision required");strict.push(t1.h.map(k=>k==="status"?"no_independently_admitted_observations":k==="filled"||k==="filled_pct"||k==="confirmed"?0:grid.includes(k)?"":x[k]));admission.push([x.code,x.indicator,n,0,n,n?"research_only":"no_data","no documented independent primary evidence at catalog definition"])}
 const forecasts=t4.filter(x=>x.status==="retrospective_only").map(x=>[x.code,x.horizon_months,x.model_family,x.model,x.code==="STEEL"?"BLOCKED_MIXED_OR_UNKNOWN_UPSTREAM":"BLOCKED_AUXILIARY_NOT_CORE",x.holdout_wape_pct,"retrospective demonstration only"]);
 return {"eu_269_quarterly_additions.csv":csv(["quarter","captured_persons_added","captured_entities_added","captured_total","event_count","scope","coverage"],quarters),"eu_269_events_validated.csv":csv(["effective_date","persons_added","entities_added","total_added","reported_active_persons","reported_active_entities","source"],eventsOut),"eu_269_dated_stock_totals.csv":csv(["snapshot_date","active_persons","active_entities","active_total","source","timing"],stockOut),"steel_independence_gate.csv":csv(["code","period","value","unit","source","provenance","admission","audit_evidence"],gate),"table1_independent.csv":csv(t1.h,strict),"independent_admission.csv":csv(["code","indicator","research_cells","independent_cells","held_cells","status","reason"],admission),"forecast_admission.csv":csv(["code","horizon_months","family","model","production_status","retrospective_wape_pct","reason"],forecasts)};
}
for(const [n,v] of Object.entries(build(inputs)))writeFileSync('reports/block0051/'+n,v);
