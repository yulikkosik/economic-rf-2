// Reproduce from repo root with pinned Git blobs; Node 18+.
import {execFileSync} from 'node:child_process';
import {writeFileSync} from 'node:fs';
const pins={
  "iea_oil_vintages.csv": "ac7186d441fa699baf098c3678bbfefbc65c4249",
  "usda_grain_estimates_2026_12.csv": "348d828f8e0692dd1f627ab2c7ea29531df3fac8",
  "cropwatch_wheat_2024_2025.csv": "3f7e2a5db95db5238113076036556a697b24fbb0",
  "steel_1997_1998_candidate.csv": "3751ed5b87d54abca673217ad9ba9bc326f3c1ec",
  "steel_1997_1998_reconciliation.csv": "64bc708cd1ad92799ba04ae60f8acee80fa40fc8"
};
const inputs=Object.fromEntries(Object.entries(pins).map(([n,sha])=>[n,execFileSync('git',['cat-file','blob',sha],{encoding:'utf8'})]));
function audit(inputs){
let tests=0;const assert=(x,m)=>{if(!x)throw Error(m);tests++},sum=a=>a.reduce((s,v)=>s+v,0),round=(v,d=3)=>+v.toFixed(d),pct=(a,b)=>100*(b/a-1);
const csv=(h,r)=>h+"\n"+r.map(x=>x.join(",")).join("\n")+"\n";
const parse=n=>inputs[n].trim().split("\n").slice(1).map(l=>l.split(","));
const oil=parse("iea_oil_vintages.csv").map(([period,published,rate,source])=>({period,published,rate:+rate,source}));
assert(new Set(oil.map(r=>r.period+"|"+r.published)).size===oil.length,"duplicate vintage");
assert(oil.every(r=>r.published>r.period&&r.rate>0&&Number.isFinite(r.rate)&&r.source.startsWith("https://www.iea.org/")),"vintage metadata");
const periods=[...new Set(oil.map(r=>r.period))].sort(),asOf=(p,cut)=>oil.filter(r=>r.period===p&&r.published<=cut).sort((a,b)=>b.published.localeCompare(a.published))[0]??null;
const revisions=periods.map(p=>{const r=oil.filter(r=>r.period===p).sort((a,b)=>a.published.localeCompare(b.published)),f=r[0],l=r.at(-1);assert(asOf(p,f.published)?.rate===f.rate,"first vintage");assert(asOf(p,"2026-12")?.rate===l.rate,"latest vintage");assert(asOf(p,p)===null,"no lookahead");return [p,f.published,f.rate,l.published,l.rate,round(l.rate-f.rate),r.length]});
const snapshots=[];for(const cut of [...new Set(oil.map(r=>r.published))].sort())for(const p of periods){const r=asOf(p,cut);assert(!r||r.published<=cut,"future vintage");snapshots.push([cut,p,r?.published??"",r?.rate??""])}
const grain=parse("usda_grain_estimates_2026_12.csv").map(([year,metric,v])=>({year,metric,v:+v}));
assert(grain.length===25&&new Set(grain.map(r=>r.year+"|"+r.metric)).size===25,"grain dimensions");
const years=[...new Set(grain.map(r=>r.year))].sort();const g=(y,k)=>grain.find(r=>r.year===y&&r.metric===k).v;const base=g(years[0],"wheat")+g(years[0],"coarse_grains");
const grains=years.map(y=>{const w=g(y,"wheat"),c=g(y,"coarse_grains"),sub=g(y,"corn")+g(y,"barley")+g(y,"oats");assert(sub<=c,"coarse component totals");return [y,w,c,w+c,round(100*(w+c)/base,2),sub,c-sub,y==="2026/27"?"current_season_estimate":"retrospective_estimate"]});
const crop=parse("cropwatch_wheat_2024_2025.csv").map(([y,k,v])=>({y,k,v:+v}));const cw=(y,k)=>crop.find(r=>r.y===y&&r.k===k).v;
const cropAudit=["2024","2025"].map(y=>{const a=cw(y,"wheat_planted_area"),v=cw(y,"wheat_yield"),p=cw(y,"wheat_production"),calculated=a*v/1e6;assert(Math.abs(calculated-p)<.01,"area yield consistency");const us=g(`${y}/${String(+y+1).slice(-2)}`,"wheat")/1000;return [y,a,v,p,round(calculated,4),round(calculated-p,4),us,round(p-us,2),round(100*(p-us)/us,2)]});
const steel=parse("steel_1997_1998_candidate.csv"),ctrl=parse("steel_1997_1998_reconciliation.csv");assert(steel.length===21,"steel candidates count");
for(const [y,n,s,t,d] of ctrl){const v=steel.filter(r=>r[0].startsWith(y+"-"));assert(v.length===+n&&sum(v.map(r=>Math.round(+r[1]*1000)))===+s&&+s-+t===+d,"steel reconciliation");assert(+d!==0,"candidate still requires review")}
const latest=periods.map(p=>asOf(p,"2026-12"));const jan=latest.find(r=>r.period==="2026-01"),oct=latest.find(r=>r.period==="2026-10");const revisionsNonzero=revisions.filter(r=>r[5]!==0);
return {"oil_revision_audit.csv":csv("period,first_publication_month,first_rate,latest_captured_publication_month,latest_captured_rate,revision_million_bpd,number_of_versions",revisions),"oil_asof_panel.csv":csv("as_of_publication_month_end,observation_period,selected_publication_month,crude_million_bpd",snapshots),"grain_wheat_coarse_index.csv":csv("marketing_year,wheat_thousand_t,coarse_grain_thousand_t,wheat_plus_coarse_thousand_t,index_2022_23_100,corn_barley_oats_subtotal,other_coarse_grain_remainder,status",grains),"cropwatch_usda_comparison.csv":csv("harvest_year,cropwatch_area_thousand_ha,cropwatch_yield_kg_ha,cropwatch_production_million_t,area_yield_product_million_t,rounding_difference_million_t,usda_wheat_million_t,difference_million_t,difference_pct_of_usda",cropAudit),"sector_audit_result.json":JSON.stringify({assertions_passed:tests,oil_observation_periods:periods.length,oil_versions:oil.length,nonzero_revisions:revisionsNonzero.length,max_abs_revision_million_bpd:Math.max(...revisions.map(r=>Math.abs(r[5]))),jan_oct_oil_change_pct:round(pct(jan.rate,oct.rate),2),jan_rate:jan.rate,oct_rate:oct.rate,grain_wheat_plus_coarse_2022_23:grains[0][3],grain_wheat_plus_coarse_2025_26:grains[3][3],grain_index_2025_26:grains[3][4],grain_index_2026_27_estimate:grains[4][4],cropwatch_area_change_pct:round(pct(cw("2024","wheat_planted_area"),cw("2025","wheat_planted_area")),2),steel_excluded:21,source_independence_not_established:true,not_national_cpi_or_total_grain:true},null,2)+"\n"};
}
for(const [n,v] of Object.entries(audit(inputs)))writeFileSync('reports/block0051/'+n,v);
