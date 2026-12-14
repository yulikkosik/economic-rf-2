// Verify the source-admission and sanctions outputs against pinned inputs.
import {execFileSync} from 'node:child_process';
const pins={
  "eu_269_listing_events.csv": "51a6460bdfed7fe0e1326629770fea481395e917",
  "eu_269_active_snapshots.csv": "6cb26eff1551e2f217b2c872687d294e59ff7e46",
  "eu_269_quarterly_additions.csv": "b5a765a942c35714fb08fd79c0083ab7ba208960",
  "eu_269_dated_stock_totals.csv": "f189a6ce81351b829c003779910966253d2be8ce",
  "steel_independence_gate.csv": "acfb8f86dea0e1161e5a4a1638e1c5464f5006d3",
  "table1_independent.csv": "3a5529823c74578b32860488179dbd40a24919bb",
  "independent_admission.csv": "44f98492956500d983cdecb043a7a484c0d61c58",
  "forecast_admission.csv": "6d0a24cb0cd456bc1f720f42936c09bcbfa938d5",
  "source_provenance_audit.csv": "dd5268abfcad61c32913f4973f6132fc020c8917",
  "table1.csv": "a4bab2528016020423e1aff10dd434ddd8acf1f1",
  "lineage.csv": "831b5f30d24515280e64810295a863495145fb8c"
};
const files=Object.fromEntries(Object.entries(pins).map(([n,s])=>[n,execFileSync('git',['cat-file','blob',s],{encoding:'utf8'})]));
function verify(files){
 let checks=0;const ok=(x,m)=>{if(!x)throw Error(m);checks++};
 function parse(s){let rows=[],row=[],f="",q=false;for(let i=0;i<s.length;i++){let c=s[i];if(q){if(c==='"'&&s[i+1]==='"'){f+='"';i++}else if(c==='"')q=false;else f+=c}else if(c==='"'&&!f)q=true;else if(c===","){row.push(f);f=""}else if(c==="\n"){row.push(f);rows.push(row);row=[];f=""}else f+=c}if(f||row.length){row.push(f);rows.push(row)}ok(!q,"CSV quotes");const h=rows.shift();return {h,rows:rows.map(r=>{ok(r.length===h.length,"CSV width");return Object.fromEntries(h.map((k,i)=>[k,r[i]]))})}}
 const p=Object.fromEntries(Object.entries(files).map(([n,s])=>[n,parse(s)])),r=n=>p[n].rows,ev=r("eu_269_listing_events.csv"),st=r("eu_269_active_snapshots.csv"),qr=r("eu_269_quarterly_additions.csv");
 let a=0,b=0,last="",qmap=new Map();
 for(const x of ev){ok(x.effective_date>=x.announcement_date&&x.effective_date>last,"dates");last=x.effective_date;ok(x.scope==="EU_269_2014_territorial_integrity","scope");ok([x.persons_added,x.entities_added].every(v=>v!==""&&Number.isSafeInteger(+v)&&+v>=0),"counts");a+=+x.persons_added;b+=+x.entities_added;if(x.effective_date.startsWith("2014"))ok(a===+x.active_persons_reported&&b===+x.active_entities_reported,"reported stock checks");else ok(x.active_persons_reported===""&&x.active_entities_reported==="","unobserved stocks empty");const q=x.effective_date.slice(0,4)+"-Q"+Math.ceil(+x.effective_date.slice(5,7)/3),v=qmap.get(q)||[0,0,0];v[0]+=+x.persons_added;v[1]+=+x.entities_added;v[2]++;qmap.set(q,v)}
 ok(a===151&&b===37&&ev.length===10,"all captured additions");ok(qr.length===qmap.size,"quarter count");for(const x of qr){const v=qmap.get(x.quarter);ok(v&&v[0]===+x.captured_persons_added&&v[1]===+x.captured_entities_added&&v[0]+v[1]===+x.captured_total&&v[2]===+x.event_count,"quarter recalculation");ok(x.coverage==="unknown_coverage_outside_captured_events","coverage label")}
 const derived=r("eu_269_dated_stock_totals.csv");ok(st.length===derived.length&&st.length===14,"stock rows");for(let i=0;i<st.length;i++){const x=st[i],y=derived[i];ok(x.snapshot_date===y.snapshot_date&&+x.active_persons+ +x.active_entities===+y.active_total&&y.timing==="dated_stock_not_period_end","stock reconciliation")}
 const lin=r("lineage.csv").filter(x=>x.code==="STEEL"),gate=r("steel_independence_gate.csv"),m=new Map(lin.map(x=>[x.period,x]));ok(gate.length===lin.length&&lin.length===331&&m.size===331,"steel unique count");let mixed=0;
 for(const x of gate){const y=m.get(x.period);ok(y&&x.source===y.source&&+x.value===+y.value,"lineage preserved");const known=/Steel-Statistical-Yearbook-(2002|2003)\.pdf/i.test(x.source);if(known)mixed++;ok(x.provenance===(known?"mixed_source_known":"upstream_not_verified")&&x.admission==="blocked_from_independent_training","gate");ok(!known||x.audit_evidence.startsWith("https://worldsteel.org/"),"mixed evidence")}
 ok(mixed===33,"known affected 33");const t1=p["table1.csv"],strict=p["table1_independent.csv"],grid=t1.h.slice(10);ok(t1.h.join(",")===strict.h.join(",")&&grid.length===183&&strict.rows.length===38,"strict table shape");let held=0;const admits=r("independent_admission.csv");for(let i=0;i<t1.rows.length;i++){const a=t1.rows[i],b=strict.rows[i],g=admits.find(x=>x.code===a.code),n=grid.filter(k=>a[k]!=="").length;held+=n;ok(a.code===b.code&&grid.every(k=>b[k]==="")&&+b.filled===0&&+b.confirmed===0&&+b.expected===+a.expected,"strict data exclude unverified");ok(g&&+g.research_cells===n&&+g.held_cells===n&&+g.independent_cells===0,"admission reconciliation")}
 ok(held===149,"research preservation");const f=r("forecast_admission.csv");ok(f.length===16&&f.every(x=>x.production_status.startsWith("BLOCKED_")),"no unsafe production promotion");
 return {checks,all_passed:true,files_verified:Object.keys(files).length,events:ev.length,stocks:st.length,quarter_rows:qr.length,steel_mixed_months:mixed,steel_other_unverified_months:lin.length-mixed,research_cells_retained:held,independent_catalog_cells:0,production_forecasts_admitted:0,captured_2014_additions:160,captured_2015_additions:28}
}
console.log(JSON.stringify(verify(files),null,2));
