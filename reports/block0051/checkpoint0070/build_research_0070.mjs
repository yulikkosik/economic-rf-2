// Run from repository root, Node 18+ and Git. Pinned inputs; no network.
import {execFileSync} from 'node:child_process';
import {writeFileSync,mkdirSync} from 'node:fs';
const pins={
  "business": "8059481fd0d8d9635bdf34fb209b18d30c29d172",
  "corp": "8d2894cdd91458fcd661866b275762ef435bb44a",
  "trade": "1515b0a4acf689c86c06cefbbe5a4ed4a8435ed6",
  "brent": "3df1e388f3f9e349e6792afe391c0269190aad4d",
  "survey": "2404a8ecced46b22ff29061821cfe575edb1a01c",
  "aux": "0ffb8eb85bb0397425374f325d697577f24afc95"
};
const inputs=Object.fromEntries(Object.entries(pins).map(([k,v])=>[k,execFileSync('git',['cat-file','blob',v],{encoding:'utf8'})]));
function analyze(inputs){
 const sum=a=>a.reduce((s,v)=>s+v,0),mean=a=>sum(a)/a.length,rd=(v,d=4)=>+v.toFixed(d),pct=(a,b)=>100*(b/a-1);
 let checks=0;const ok=(v,m)=>{if(!v)throw Error(m);checks++};
 const parse=s=>{const [h,...r]=s.trim().split("\n"),keys=h.split(",");return r.map(l=>{const a=l.split(",");ok(a.length===keys.length,"CSV width");return Object.fromEntries(keys.map((k,i)=>[k,a[i]]))})},csv=(h,r)=>h+"\n"+r.map(a=>a.join(",")).join("\n")+"\n";
 const corp=parse(inputs.corp),biz=parse(inputs.business),trade=parse(inputs.trade),brent=parse(inputs.brent),survey=parse(inputs.survey);
 const m=(key,y)=>+corp.find(r=>r.metric===key)[`fy${y}_million_rub`];
 const company=[2024,2025].map(y=>{const d=m("long_term_debt",y)+m("current_portion_long_term_debt",y),cash=m("cash_equivalents",y),ca=m("current_assets",y),cl=m("current_liabilities",y),revenue=m("revenue",y);
 ok(m("total_assets",y)===m("total_liabilities",y)+m("total_equity",y),"balance sheet");ok(m("cash_start",y)+m("operating_cash_flow",y)+m("investing_cash_flow",y)+m("financing_cash_flow",y)+m("fx_cash_effect",y)===cash,"cash flow bridge");
 return [y,d,cash,d-cash,rd(ca/cl),rd(cash/cl),rd(100*m("operating_profit",y)/revenue),rd(100*m("profit",y)/revenue),rd(100*m("operating_cash_flow",y)/revenue),"company_only_not_national_or_bank_LCR"]});
 const sector=biz.map(r=>{const n=k=>r[k]===""?null:+r[k],a=n("registrations_2024_11m"),b=n("registrations_2025_11m"),c=n("liquidations_2024_11m"),d=n("liquidations_2025_11m"),e=n("bankruptcy_reported_2024_11m"),f=n("bankruptcy_reported_2025_11m");const change=(a,b)=>a!==null&&b!==null&&a>0?rd(pct(a,b)):"";return [r.sector_code,a??"",b??"",c??"",d??"",e??"",f??"",change(a,b),change(c,d),change(e,f),a!==null&&c!==null?a-c:"",b!==null&&d!==null?b-d:"",b!==null&&d!==null?rd(d/b):"","11_months_not_first_recognition_series"]});
 const paired=sector.filter(r=>r[11]!==""&&!r[0].includes(".")&&r[0]!=="ALL");ok(paired.length===8,"nonoverlap matched sectors");
 const reg0=sum(paired.map(r=>r[1])),reg1=sum(paired.map(r=>r[2])),liq0=sum(paired.map(r=>r[3])),liq1=sum(paired.map(r=>r[4]));
 // Direct web readback control for 2025–2026 US customs and 2024–2025 EIA.
 const tm=new Map(trade.map(r=>[r.period,[+r.us_exports_to_ru_million_usd,+r.us_imports_from_ru_million_usd]]));const bm=new Map(brent.map(r=>[r.period,+r.brent_usd_per_barrel]));
 const truth2025=[[35.2,196],[45.1,344.3],[46.2,523.2],[46.5,492.1],[48.8,539.5],[52.5,405.2],[52.5,338.7],[49.3,201.9],[55.4,158.5],[52.3,226.6],[51.6,190.4],[47.1,160.2]],truth2026=[[41.3,212.9],[37.8,299.6],[58.3,366.2],[50.5,413.8],[46.8,299.6],[45,160],[66.4,204],[47.5,259.6],[57.2,196],[53.9,359.9]];
 const audit=[];for(const [year,vals] of [[2025,truth2025],[2026,truth2026]])for(let i=0;i<vals.length;i++){const p=year+"-"+String(i+1).padStart(2,"0"),a=tm.get(p);ok(a&&a[0]===vals[i][0]&&a[1]===vals[i][1],"Census source mismatch "+p);audit.push(["US_CENSUS",p,2,"matched","https://www.census.gov/foreign-trade/balance/c4621.html"])}
 for(const [y,vals] of [[2024,[80.12,83.48,85.41,89.94,81.75,82.25,85.15,80.36,74.02,75.63,74.35,73.86]],[2025,[79.27,75.44,72.73,68.13,64.45,71.44,71.04,67.87,67.99,64.54,63.8,62.54]]])for(let i=0;i<vals.length;i++){const p=y+"-"+String(i+1).padStart(2,"0");ok(bm.get(p)===vals[i],"EIA source mismatch "+p);audit.push(["EIA_BRENT",p,1,"matched","https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?f=M&n=PET&s=RBRTE"])}
 // One-sided structural break screening: prior 24 months median baseline, no future values.
 const med=a=>{const v=a.slice().sort((a,b)=>a-b),n=v.length;return n%2?v[(n-1)/2]:(v[n/2-1]+v[n/2])/2};
 const changes=[];for(const [code,arr] of [["US_MIRROR_EXPORT",trade.map(r=>[r.period,+r.us_imports_from_ru_million_usd])],["US_MIRROR_IMPORT",trade.map(r=>[r.period,+r.us_exports_to_ru_million_usd])],["BRENT",brent.filter(r=>r.period>="2019-01").map(r=>[r.period,+r.brent_usd_per_barrel])]]){for(let i=24;i<arr.length;i++){const history=arr.slice(i-24,i).map(r=>r[1]),base=med(history),mad=med(history.map(v=>Math.abs(v-base))),scale=1.4826*mad,score=scale>0?(arr[i][1]-base)/scale:null;ok(arr[i-1][0]<arr[i][0],"past-only baseline");changes.push([code,arr[i][0],arr[i][1],rd(base),rd(mad),score===null?"":rd(score),score===null?"undefined":score<-3?"low":score>3?"high":"none","retrospective_snapshot_not_crisis_probability"])}}
 const signals=changes.filter(r=>["low","high"].includes(r[6]));
 // Normalized budget/inflation model. Every parameter is hypothetical, not calibrated for Russia.
 const scenarios=[];for(const shock of [-.3,-.15,0,.15])for(const fx of [0,.15,.3])for(const pass of [.1,.3,.5])for(const energyShare of [.2,.3,.4]){
 const initialRevenue=100,initialSpend=110,initialPrice=100;const oilReceipts=initialRevenue*energyShare*(1+shock)*(1+fx),otherReceipts=initialRevenue*(1-energyShare)*(1-.05),price=initialPrice*(1+.04+pass*fx+.05*Math.max(0,-shock)),spend=initialSpend*(1+.05+.5*(price/initialPrice-1)),rev=oilReceipts+otherReceipts;ok(rev>0&&spend>0&&price>0,"scenario domain");scenarios.push([shock,fx,pass,energyShare,rd(price-100),rd(rev),rd(spend),rd(spend-rev),"hypothetical_index_not_Russian_forecast"])}
 ok(scenarios.length===108,"scenario size");
 const ready=JSON.parse(inputs.aux);ok(ready.core_independent_cells===0,"no promotion");
 return {"corporate_financial_metrics.csv":csv("year,disclosed_long_debt_including_current_m_rub,cash_m_rub,net_debt_m_rub,current_ratio,cash_ratio,operating_margin_pct,profit_margin_pct,operating_cash_flow_to_revenue_pct,status",company),"sector_business_dynamics.csv":csv("sector,registrations_2024_11m,registrations_2025_11m,liquidations_2024_11m,liquidations_2025_11m,bankruptcies_2024_11m,bankruptcies_2025_11m,registration_change_pct,liquidation_change_pct,bankruptcy_change_pct,net_registrations_2024,net_registrations_2025,liquidation_registration_ratio_2025,status",sector),"direct_source_recheck.csv":csv("source,period,numeric_values,status,url",audit),"structural_signal_screen.csv":csv("series,period,actual,prior24_median,prior24_mad,robust_z,signal,status",changes),"normalized_macro_scenarios.csv":csv("export_price_shock,fx_depreciation,price_pass_through,energy_revenue_share,conditional_price_growth_pct,revenue_index_base100,spending_index_base110,deficit_index_points,status",scenarios),"research_summary.json":JSON.stringify({checks,source_values_rechecked:sum(audit.map(r=>r[2])),company,matched_sector_count:paired.length,matched_sector_registrations_2024:reg0,matched_sector_registrations_2025:reg1,matched_sector_liquidations_2024:liq0,matched_sector_liquidations_2025:liq1,net_registrations_2024:reg0-liq0,net_registrations_2025:reg1-liq1,signal_observations:changes.length,flagged_signals:signals.length,scenarios:scenarios.length,core_research_cells:ready.core_research_cells,core_independent_cells:ready.core_independent_cells,limitations:"source snapshots rechecked only for selected periods; corporate metrics not national; no probability or macro forecast; no bank LCR inputs"},null,2)+"\n"};
}
mkdirSync('reports/block0051/checkpoint0070/',{recursive:true});for(const [n,v] of Object.entries(analyze(inputs)))writeFileSync('reports/block0051/checkpoint0070/'+n,v);
