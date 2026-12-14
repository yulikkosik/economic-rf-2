// Node.js >=18; execute at repository root.
import {readFileSync,writeFileSync} from 'node:fs';
const names=["us_census_trade_monthly_1992_2018.csv","us_census_trade_monthly.csv","us_census_trade_annual_published_1992_2018.csv","us_census_trade_annual_published.csv","eia_brent_monthly.csv"];
const files=Object.fromEntries(names.map(n=>[n,readFileSync('data/raw/android0060/'+n,'utf8')]));
function panel(files){
const parse=n=>files[n].trim().split("\n").slice(1).map(l=>l.split(","));
const u=[...parse("us_census_trade_monthly_1992_2018.csv"),...parse("us_census_trade_monthly.csv")],a=[...parse("us_census_trade_annual_published_1992_2018.csv"),...parse("us_census_trade_annual_published.csv")],b=parse("eia_brent_monthly.csv"),um=new Map(u.map(([p,e,i])=>[p,[+e,+i]])),bm=new Map(b.map(([p,v])=>[p,+v]));
const assert=(v,m)=>{if(!v)throw Error(m)},sum=arr=>arr.reduce((s,v)=>s+v,0),rd=(v,d=1)=>+v.toFixed(d),period=(y,m)=>`${y}-${String(m).padStart(2,"0")}`;
assert(um.size===418&&u.length===418&&bm.size===431&&b.length===431,"source rows");const rec=[];
for(const [y,n,e,i] of a){const months=Array.from({length:+n},(_,j)=>um.get(period(y,j+1)));assert(months.every(Boolean),"annual month missing "+y);const de=rd(sum(months.map(v=>v[0]))-Number(e)),di=rd(sum(months.map(v=>v[1]))-Number(i));assert(Math.abs(de)<=.65&&Math.abs(di)<=.65,"reconcile "+y);rec.push([y,n,de,di]);}
const rows=[];for(let y=1991;y<=2021;y++){for(let q=1;q<=4;q++){const ms=Array.from({length:3},(_,i)=>period(y,(q-1)*3+i+1)),us=ms.map(m=>um.get(m)),bs=ms.map(m=>bm.get(m));assert(bs.every(Number.isFinite),"Brent missing");assert(y===1991?us.every(v=>v===undefined):us.every(Boolean),"unexpected trade gap");rows.push([`${y}-Q${q}`,"quarter",us.every(Boolean)?rd(sum(us.map(v=>v[1]))):"",us.every(Boolean)?rd(sum(us.map(v=>v[0]))):"",rd(sum(bs)/3,2),us.filter(Boolean).length,3])}}
for(let y=2022;y<=2026;y++)for(let m=1;m<=(y===2026?11:12);m++){const p=period(y,m),us=um.get(p),bv=bm.get(p);assert(Number.isFinite(bv),"Brent gap");assert(p==="2026-11"?!us:!!us,"trade gap");rows.push([p,"month",us?us[1]:"",us?us[0]:"",bv,us?1:0,1])}
assert(rows.length===183&&rows.filter(r=>r[2]!=="").length===178,"panel coverage");
const csv=(h,r)=>h+"\n"+r.map(v=>v.join(",")).join("\n")+"\n";
return {"historical_panel_1991_2026.csv":csv("period,frequency,ru_exports_to_us_mirror_million_usd,ru_imports_from_us_mirror_million_usd,brent_usd_per_barrel_mean_of_monthly_averages,us_observed_months,brent_observed_months",rows),"us_annual_reconciliation.csv":csv("year,observed_months,export_sum_minus_published_million_usd,import_sum_minus_published_million_usd",rec)}
}
for(const [name,content] of Object.entries(panel(files)))writeFileSync('reports/android0060/'+name,content);
