// Reproduce ANDROID-0063: node reports/block0051/build_tables.mjs
// Run from repository root after fetching main and engie-chat-sync (pinned blobs).
import {execFileSync} from 'node:child_process';
import {writeFileSync,mkdirSync} from 'node:fs';
const pins={
  "brazilHistoricalMonthly": {"ref":"engie-chat-sync","path":"data/brazil_historical_recovery/runs/49633699971-1/monthly.csv","blob":"0bb8b927944ba36ffd3bc171f7ea2248c3143bdf"},
  "brazilDecemberMonthly": {"ref":"engie-chat-sync","path":"data/brazil_december_0126/runs/49470382372-1/monthly.csv","blob":"29ff4d835b39e48ca662b566be62c709e3ce2ea9"},
  "brazilDecemberPassport": {"ref":"engie-chat-sync","path":"reports/block0051/brazil_december_admission_0126/passport.json","blob":"42593a6da28f196d87ae5e8b488097bb9479e634"},
  "brazilFobMonthly": {"ref":"engie-chat-sync","path":"data/brazil_fob_0124/runs/49394313815-1/monthly.csv","blob":"6a747ed5805ae7d364ebcf5b69091202cc98758c"},
  "brazilFobPassport": {"ref":"engie-chat-sync","path":"reports/block0051/brazil_fob_admission_0124/passport.json","blob":"654fd8f5035110bdd257d5b65a09f468e15436fa"},
  "catalog": {
    "ref": "main",
    "path": "data/catalog.csv",
    "blob": "f46731030755cb65187a884bbb219642b08c0c89"
  },
  "steelMain": {
    "ref": "main",
    "path": "data/history_steel.csv",
    "blob": "9e9186480fe28be7805fbf87893f3700dc222b97"
  },
  "steel2014": {
    "ref": "engie-chat-sync",
    "path": "reports/steel_2014_0049.csv",
    "blob": "c7dc6f1f994b3690b4bb6e8244628614259f4b12"
  },
  "steelEarly": {
    "ref": "engie-chat-sync",
    "path": "reports/block0051/steel_2011_2013.csv",
    "blob": "17a098290493d490bd1cd31770bc1e5336f83b6b"
  },
  "usEarly": {
    "ref": "engie-chat-sync",
    "path": "data/raw/android0060/us_census_trade_monthly_1992_2018.csv",
    "blob": "d93585253075916d14f6f64a9d779a66ff7712e8"
  },
  "usLate": {
    "ref": "engie-chat-sync",
    "path": "data/raw/android0060/us_census_trade_monthly.csv",
    "blob": "1515b0a4acf689c86c06cefbbe5a4ed4a8435ed6"
  },
  "brent": {
    "ref": "engie-chat-sync",
    "path": "data/raw/android0060/eia_brent_monthly.csv",
    "blob": "3df1e388f3f9e349e6792afe391c0269190aad4d"
  },
  "mirror": {
    "ref": "main",
    "path": "reports/mirror_months.csv",
    "blob": "007319dc499fdf20a27bb1c9484b05d54e4bf6e0"
  },
  "routes": {
    "ref": "main",
    "path": "reports/route_months.csv",
    "blob": "7933a2aeb9e2bb15cdc8b140c6b7c15c694453d9"
  },
  "grain": {
    "ref": "main",
    "path": "data/history_grain.csv",
    "blob": "c757800e8b2dd09b2a34be0ad2a7bc98bad12ddd"
  },
  "audited": {
    "ref": "main",
    "path": "reports/audited.csv",
    "blob": "8263ec693cff373d7061267cf768290922451558"
  },
  "euFirstListings": {
    "ref": "engie-chat-sync",
    "path": "reports/block0051/core_admission_0118/eu_first_listings_2014_h1.csv",
    "blob": "bf00cd28a60d4c2f75119bc02877faeeca51b49d"
  },
  "eu1920Passport": {"ref":"engie-chat-sync","path":"reports/block0051/eu_2019_2020_passport.json","blob":"30426dedd1345af7ad808dd8031d93e3d2bb5565"},
  "eu1920_s19": {"ref":"engie-chat-sync","path":"data/eu_2019_gap/runs/49651061731-1/snapshot_2019_september/source.txt","blob":"c0bc4b3ae68f1fe1ae29400fba006a9a9c9e3667"},
  "eu1920_s20": {"ref":"engie-chat-sync","path":"data/eu_2020_gap/runs/49654279375-1/snapshot_2020_september/source.txt","blob":"1c6cfa7803d72b3b34bfda4584e8e5e9fc3d579b"},
  "eu1920_a19": {"ref":"engie-chat-sync","path":"data/eu_2019_gap/runs/49651061731-1/add_2019_409/source.txt","blob":"addb9a193ec7429ba1b966400610b74f0f1476d1"},
  "eu1920_a20jan": {"ref":"engie-chat-sync","path":"data/eu_2019_gap/runs/49651061731-1/add_2020_119/source.txt","blob":"533a64f50f6c341d8b32b279f77d1f912473c69c"},
  "eu1920_a20oct": {"ref":"engie-chat-sync","path":"data/eu_2020_gap/runs/49654279375-1/add_2020_october/source.txt","blob":"ed4528748ef95ec2365bf8bc89e3062390ad9d03"},
  "euSep2022Review": {"ref":"engie-chat-sync","path":"reports/block0051/eu_2022_sep_review.json","blob":"f59710e0d0013516bd8945d725f5e45062013d51"},
  "euTwoCellReview": {"ref":"engie-chat-sync","path":"reports/block0051/eu_two_cell_review.json","blob":"1d4749515ae5333b350530c04f1244ca842b3ad2"},
  "eu2021Q2Review": {"ref":"engie-chat-sync","path":"reports/block0051/eu_2021_q2_review.json","blob":"f599b0b05ac932d4ac8ec401d196e76eae7ae471"},
  "eu2021Q3Review": {"ref":"engie-chat-sync","path":"reports/block0051/eu_2021_q3_review.json","blob":"32c7bc217b5f21af6fc2ac36f75dcddf92d8f5bf"},
  "eu2021Q4Review": {"ref":"engie-chat-sync","path":"reports/block0051/eu_2021_q4_review.json","blob":"c309d407e6474f864d3d79fed707440bbc19a817"},
  "eu1920_r20": {"ref":"engie-chat-sync","path":"data/eu_2020_gap/runs/49654279375-1/amendment_2020_september/source.txt","blob":"138ac6812fa8a30ae5fb10c1a2b607ea2cc3dd4c"},
  "eu1618Passport": {"ref":"engie-chat-sync","path":"reports/block0051/eu_2016_2018_passport.json","blob":"4a2fc21d058a07c05a1fc6e57a59396869efa6e6"},
  "euSnapshot2016": {"ref":"engie-chat-sync","path":"data/eu_2016_2020_legal/runs/49650737594-1/snapshot_2016/source.txt","blob":"4aa1ea0d32193b4fc21e419e310e3c94ae4f9d29"},
  "euSnapshot2017": {"ref":"engie-chat-sync","path":"data/eu_2016_2020_legal/runs/49650737594-1/snapshot_2017/source.txt","blob":"3604b4c94f0a0e3ca50059c126a6b03766c33771"},
  "euSnapshot2018": {"ref":"engie-chat-sync","path":"data/eu_2016_2020_legal/runs/49650737594-1/snapshot_2018/source.txt","blob":"fad8780cd6a43ce6f11a4ccede1cf3013d40a001"},
  "euSnapshot2019March": {"ref":"engie-chat-sync","path":"data/eu_2019_gap/runs/49651061731-1/snapshot_2019_march/source.txt","blob":"43e8fe6e1918ffc0946641aceccd492b06d367bc"},
  "eu2015Passport": {"ref":"engie-chat-sync","path":"reports/block0051/eu_2015_passport.json","blob":"138b150af28da27e722a6eefb0fb48e46cc73249"},
  "eu2015_feb_additions": {"ref":"engie-chat-sync","path":"data/eu_2015_legal/runs/49648900278-1/feb_additions/source.txt","blob":"f1e999bf7d0394779bc8a1500d74273055c3e048"},
  "eu2015_mar_amendments": {"ref":"engie-chat-sync","path":"data/eu_2015_legal/runs/49648900278-1/mar_amendments/source.txt","blob":"5df0953bf0705c16eb75f540d02e7bb71ec82db4"},
  "eu2015_sep_amendments": {"ref":"engie-chat-sync","path":"data/eu_2015_legal/runs/49648900278-1/sep_amendments/source.txt","blob":"90394d48d92f35280f09741f240586872b7c1d16"},
  "eu2015_consolidated_snapshot": {"ref":"engie-chat-sync","path":"data/eu_2015_legal/runs/49648900278-1/consolidated_snapshot/source.txt","blob":"70dfd28fc3c8ee5a87251672dfedce52ec15d450"},
  "euQ4Passport": {"ref":"engie-chat-sync","path":"reports/block0051/eu_q4_2014_passport.json","blob":"0b349bc44fa693333d86ed60c8f56af5fed86813"},
  "euQ4Annex": {"ref":"engie-chat-sync","path":"data/eu_archive_recovery/runs/49636377909-1/eu269/annex_rows.csv","blob":"dd9301db3b80b981b045bba2d9fef2972d655f70"},
  "euAdmissionPassport": {
    "ref": "engie-chat-sync",
    "path": "reports/block0051/core_admission_0118/eu_admission_passport.json",
    "blob": "973b964be5aafa6f5d244c90e09717fa07dd7b35"
  },
  "steel1996_1997Partial": {"ref":"engie-chat-sync","path":"reports/block0051/steel_1996_1997_partial.csv","blob":"f81ee8fb6424aab2a6498ebc43c22e885e3307b2"},
  "steel1997q4_1998Visual": {"ref":"engie-chat-sync","path":"reports/block0051/steel_1997q4_1998_visual.csv","blob":"8b4223b66c2263408047c9ac07f260e0c9b688d0"},
  "steel1992_1995": {
    "ref": "engie-chat-sync",
    "path": "reports/block0051/steel_1992_1995.csv",
    "blob": "cdd952958955215d78dda783b5a0eaf8e353f866"
  },
  "steel1999_2010": {
    "ref": "engie-chat-sync",
    "path": "reports/block0051/steel_1999_2010.csv",
    "blob": "0e7b79713a8f19536e631373e492a93663f0b3ad"
  },
  "iea": {
    "ref": "engie-chat-sync",
    "path": "reports/block0051/iea_oil_vintages.csv",
    "blob": "ac7186d441fa699baf098c3678bbfefbc65c4249"
  },
  "romir": {
    "ref": "engie-chat-sync",
    "path": "reports/block0051/romir_fmcg_observations.csv",
    "blob": "16561e9d2898536d16150bbd505bf327cd2602a9"
  }
};
const inputs=Object.fromEntries(Object.entries(pins).map(([k,v])=>[k,execFileSync('git',['cat-file','blob',v.blob],{encoding:'utf8',maxBuffer:20*1024*1024})]));
function build(inputs){
 const assert=(c,m)=>{if(!c)throw Error(m)},sum=a=>a.reduce((s,v)=>s+v,0),mean=a=>sum(a)/a.length,round=(v,d=6)=>Number(v.toFixed(d)),finite=v=>typeof v==="number"&&Number.isFinite(v),fmt=v=>v===null||v===undefined?"":typeof v==="number"?round(v):v;
 function parse(s,sep=","){s=s.replace(/^\uFEFF/,"");let rows=[],row=[],f="",quoted=false;for(let i=0;i<s.length;i++){let c=s[i];if(quoted){if(c==='"'&&s[i+1]==='"'){f+='"';i++}else if(c==='"')quoted=false;else f+=c}else if(c==='"'&&f==="")quoted=true;else if(c===sep){row.push(f);f=""}else if(c==="\n"){row.push(f.replace(/\r$/,""));rows.push(row);row=[];f=""}else f+=c}assert(!quoted,"unclosed CSV quote");if(f!==""||row.length){row.push(f.replace(/\r$/,""));rows.push(row)}const header=rows.shift();return rows.filter(r=>r.some(Boolean)).map(r=>{assert(r.length===header.length,"CSV width");return Object.fromEntries(header.map((k,i)=>[k,r[i]]))})}
 const csv=(head,rows)=>[head,...rows].map(r=>r.map(v=>{v=String(fmt(v));return /[",\n\r]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v}).join(",")).join("\n")+"\n";
 const month=(y,m)=>`${y}-${String(m).padStart(2,"0")}`,ord=p=>Number(p.slice(0,4))*12+Number(p.slice(5))-1,fromOrd=n=>month(Math.floor(n/12),n%12+1),next=(p,n)=>fromOrd(ord(p)+n),isMonth=p=>/^\d{4}-(0[1-9]|1[0-2])$/.test(p);
 const grid=[...Array.from({length:31},(_,j)=>Array.from({length:4},(_,i)=>`${1991+j}-Q${i+1}`)).flat(),...Array.from({length:59},(_,j)=>fromOrd(2022*12+j))];assert(grid.length===183,"grid");
 const catalog=parse(inputs.catalog,"|");assert(catalog.length===38&&new Set(catalog.map(x=>x.code)).size===38,"catalog");
 const series=new Map(),lineage=[],gaps=[],quarantine=[];
 const newSeries=(code,label,geo,unit,freq,layer,agg,status,source)=>{assert(!series.has(code),"duplicate series");const s={code,label,geo,unit,freq,layer,agg,status,source,monthly:new Map(),annual:new Map(),cells:new Map(),confirmedMonths:new Set()};series.set(code,s);return s};
 for(const c of catalog)newSeries(c.code,c.indicator,c.geography,c.unit,c.frequency,"catalog","sum","no_admitted_observation",c.sources);
 const steel=series.get("STEEL");steel.status="research_estimate_not_independently_confirmed";steel.source="worldsteel, archived publications; upstream independence not established";
 function add(s,p,v,source,status=s.status){assert(isMonth(p)&&p>="1991-01"&&p<="2026-11"&&finite(v)&&v>=0&&!s.monthly.has(p),"invalid/duplicate "+s.code+" "+p);s.monthly.set(p,v);lineage.push([s.code,p,v,s.unit,source,status,"2026-12-14","original release date not verified; retrospective only"])}
 for(const k of ["steel1992_1995","steel1996_1997Partial","steel1997q4_1998Visual","steel1999_2010","steelEarly","steel2014","steelMain"])for(const r of parse(inputs[k]))add(steel,r.period,Math.round(Number(r.Russia_Mt)*1000),r.url);
 // Use only the approved quarter. The annual series is a separate vintage.
 const q4Steel=JSON.parse(execFileSync("python3",["scripts/steel_quarter.py","export"],{encoding:"utf8"}));
 assert(q4Steel.status===steel.status && q4Steel.confirmed===false && steel.unit==="тис. т" &&
        steel.geo==="РФ" && steel.freq==="M" && q4Steel.period==="2002-Q4","steel review scope");
 assert(q4Steel.overlap.length===9 && q4Steel.overlap.every((v,i)=>steel.monthly.get(month(2002,i+1))===v),
        "steel Jan-Sep overlap mismatch");
 for(const [period,value] of Object.entries(q4Steel.months)){
   assert(/^2002-1[012]$/.test(period) && Number.isSafeInteger(value) && value>0,"reviewed crude steel");
   add(steel,period,value,q4Steel.url);
   lineage.at(-1)[6]=q4Steel.snapshot;
   lineage.at(-1)[7]="The Coal Trader / Bloomberg-IISI revised monthly series; mixed upstream possible; annual vintage differs; research only; sha256="+q4Steel.sha256;
 }
 const legal=series.get("SANCTION_ADD"), legalPassport=JSON.parse(inputs.euAdmissionPassport), legalRows=parse(inputs.euFirstListings);
 const legalStatus="verified_eu_legal_first_listings";
 assert(legalRows.length===63&&new Set(legalRows.map(r=>r.name.toLowerCase().trim())).size===63,"unique EU subjects");
 assert(legalPassport.code==="SANCTION_ADD"&&legalPassport.core_confirmed===2,"admission scope");
 assert(legalRows.every((r,i)=>+r.ordinal===i+1&&r.type===(i<61?"person":"entity")&&r.legal_source.startsWith("https://eur-lex.europa.eu/")),"EU annex structure");
 const legalDates=new Map();
 for(const r of legalRows)legalDates.set(r.listing_date,(legalDates.get(r.listing_date)||0)+1);
 assert(JSON.stringify(Object.fromEntries(legalDates))===JSON.stringify(legalPassport.first_listing_dates),"legal date control");
 const legalMonths=new Map();
 for(const r of legalRows){const m=r.listing_date.slice(0,7);legalMonths.set(m,(legalMonths.get(m)||0)+1)}
 assert(Object.keys(legalPassport.monthly).join(",")==="2014-01,2014-02,2014-03,2014-04,2014-05,2014-06","complete reviewed interval");
 legal.status=legalStatus;legal.source="EU Regulation 269/2014 first targeted list; H1 and Q4 2014, 2015–2020; reviewed complete intervals in targeted-list scope";
 for(const [m,v] of Object.entries(legalPassport.monthly)){
   assert(Number.isSafeInteger(v)&&v>=0&&v===(legalMonths.get(m)||0),"EU month count");
   const source=v?legalPassport.sources[4]:legalPassport.sources[5];
   add(legal,m,v,source,legalStatus);legal.confirmedMonths.add(m);
   lineage.at(-1)[7]="EU legal issuer; initial list; dates from original annex; zero only in documented no-addition months; see core_admission_0118/eu_admission_passport.json";
 }
 const q4p=JSON.parse(inputs.euQ4Passport), q4annex=parse(inputs.euQ4Annex);
 assert(q4p.code==="SANCTION_ADD"&&q4p.confirmed_new_cells===1&&q4annex.length===160&&q4annex.every((r,i)=>+r.ordinal===i+1&&r.source_sha256===q4p.source_pdf_sha256),"Q4 original annex structure");
 assert(new Set(q4annex.map(r=>r.name_column.normalize("NFKC").toLowerCase().trim())).size===160,"Q4 annex unique names");
 const q4rows=q4annex.filter(r=>r.listing_date>="2014-10-01"&&r.listing_date<="2014-12-31");
 assert(q4rows.length===18&&q4rows.every(r=>r.listing_date==="2014-11-29")&&JSON.stringify(q4rows.map(r=>+r.ordinal))===JSON.stringify(q4p.new_ordinals),"Q4 new identities");
 assert(Object.keys(q4p.monthly).join(",")==="2014-10,2014-11,2014-12","Q4 complete interval");
 for(const [m,value] of Object.entries(q4p.monthly)){
   assert(Number.isSafeInteger(value)&&value===q4rows.filter(r=>r.listing_date.startsWith(m)).length,"Q4 monthly legal count");
   add(legal,m,value,value?q4p.source_urls.addition:q4p.source_urls.chronology,legalStatus);legal.confirmedMonths.add(m);
   lineage.at(-1)[6]="2026-12-15";lineage.at(-1)[7]="Scoped EU legal first listings; 1225/2014 replacement excluded; complete interval reviewed; see eu_q4_2014_passport.json";
 }
 const p15=JSON.parse(inputs.eu2015Passport);
 const a15=inputs.eu2015_feb_additions.split("\n").filter(x=>/^\s+\d+\.\s+.+16\.2\.2015\s*$/.test(x)).map(x=>Number(x.match(/^\s+(\d+)\./)[1]));
 assert(p15.code==="SANCTION_ADD"&&p15.confirmed_new_cells===4&&JSON.stringify(a15)===JSON.stringify([...Array.from({length:19},(_,i)=>133+i),...Array.from({length:9},(_,i)=>29+i)]),"2015 original act ordinals");
 assert(inputs.eu2015_mar_amendments.includes("entry for one deceased person should be deleted")&&inputs.eu2015_sep_amendments.includes("deceased person should be deleted"),"2015 amendments");
 assert(["2015/240","2015/427","2015/1514"].every(x=>inputs.eu2015_consolidated_snapshot.split("\\f")[0].includes(x)),"2015 amendment index");
 assert(Object.keys(p15.monthly).join(",")===Array.from({length:12},(_,i)=>month(2015,i+1)).join(","),"2015 calendar");
 for(const [m,val] of Object.entries(p15.monthly)){
   assert(val===(m==="2015-02"?a15.length:0),"2015 reviewed flow");
   add(legal,m,val,val?p15.source_urls.addition:p15.source_urls.snapshot,legalStatus);legal.confirmedMonths.add(m);
   lineage.at(-1)[6]="2026-12-15";lineage.at(-1)[7]="EU Regulation 269/2014 scoped first listings; complete amendment chronology; see eu_2015_passport.json";
 }
 const p18=JSON.parse(inputs.eu1618Passport);
 assert(p18.code==="SANCTION_ADD"&&p18.confirmed_new_cells===12,"2016–18 scope");
 function readLegalDates(text){
   const counts={};
   for(const l of text.split("\n").filter(x=>/^\s+\d+\.\s+.*\s\d{1,2}\.\d{1,2}\.20(16|17|18)\s*$/.test(x))){
     const [d,m,y]=l.trim().split(/\s+/).at(-1).split(".");
     const k=y+"-"+m.padStart(2,"0")+"-"+d.padStart(2,"0");counts[k]=(counts[k]||0)+1;
   }
   return Object.entries(counts).sort();
 }
 for(const year of [2016,2017,2018,2019]){
   const txt=year===2019?inputs.euSnapshot2019March:inputs["euSnapshot"+year];
   assert(JSON.stringify(readLegalDates(txt))===JSON.stringify(Object.entries(p18.events).filter(([d])=>+d.slice(0,4)<=year).sort()),"2016–18 dated annex stability");
   if(year!==2019)assert(p18.amendments_reviewed[year].every(x=>inputs.euSnapshot2019March.split("\\f").slice(0,2).join("").includes(x)),"2016–18 amendment chronology");
 }
 assert(Object.keys(p18.monthly).join(",")===Array.from({length:36},(_,i)=>month(2016+Math.floor(i/12),i%12+1)).join(","),"2016–18 complete months");
 for(const [m,val] of Object.entries(p18.monthly)){
   const es=Object.entries(p18.events).filter(([d])=>d.startsWith(m));
   assert(val===sum(es.map(([,n])=>n)),"2016–18 reviewed flow");
   add(legal,m,val,val?p18.acts[es[0][0]]:p18.sources.find(x=>x.year===+m.slice(0,4)).url,legalStatus);legal.confirmedMonths.add(m);
   lineage.at(-1)[6]="2026-12-15";lineage.at(-1)[7]="Scoped legal first designations; reviewed amendment chronology and dated annex; see eu_2016_2018_passport.json";
 }
 const p20=JSON.parse(inputs.eu1920Passport);
 assert(p20.code==="SANCTION_ADD"&&p20.confirmed_new_cells===8,"2019–20 scope");
 for(const k of ["a19","a20jan","a20oct"]){
   const rows=inputs["eu1920_"+k].split("\n").filter(l=>/^\s*[‘']?\d+\.\s/.test(l)&&l.includes(p20.original_dates[k])).map(l=>+l.match(/^\s*[‘']?(\d+)\./)[1]);
   assert(JSON.stringify(rows)===JSON.stringify(p20.original_ordinals[k]),"2019–20 original act ordinals");
 }
 assert(p20.amendment_index_2019.every(x=>inputs.eu1920_s19.split("\\f").slice(0,3).join("").includes(x)),"2019 amendments");
 assert(p20.amendment_index_2020.slice(0,3).every(x=>inputs.eu1920_s20.split("\\f").slice(0,3).join("").includes(x))&&inputs.eu1920_r20.includes("41 individuals and 28 entities"),"2020 amendments");
 assert(Object.keys(p20.monthly).join(",")===Array.from({length:24},(_,i)=>month(2019+Math.floor(i/12),i%12+1)).join(","),"2019–20 complete months");
 for(const [m,val] of Object.entries(p20.monthly)){
   const es=Object.entries(p20.events).filter(([d])=>d.startsWith(m));
   assert(val===sum(es.map(([,n])=>n)),"2019–20 reviewed flow");
   add(legal,m,val,val?p20.acts[es[0][0]]:p20.end_2020,legalStatus);legal.confirmedMonths.add(m);
   lineage.at(-1)[6]="2026-12-16";lineage.at(-1)[7]="Scoped legal first designations; original addition acts and complete amendment chronology; see eu_2019_2020_passport.json";
 }
 const p2=JSON.parse(inputs.euTwoCellReview);
 assert(p2.id==="eu_2021q1_2022jan_first_listings_v1"&&p2.code==="SANCTION_ADD"&&p2.unit===legal.unit&&p2.status===legalStatus,"two-cell review scope");
 assert(JSON.stringify(p2.observations.map(x=>[x.period,x.value]))===JSON.stringify([["2021-Q1",0],["2022-01",0]]),"two-cell exact review");
 assert(JSON.stringify(p2.observations[0].months)===JSON.stringify({"2021-01":0,"2021-02":0,"2021-03":0})&&JSON.stringify(p2.observations[1].months)===JSON.stringify({"2022-01":0}),"two-cell complete periods");
 assert(p2.observations[0].source_url.includes("2021/446")&&p2.observations[1].proof.includes("2022-02-28"),"two-cell legal chronology");
 for(const obs of p2.observations)for(const [m,v] of Object.entries(obs.months)){
   assert(!legal.monthly.has(m),"two-cell duplicate");
   add(legal,m,v,obs.source_url,legalStatus);
   legal.confirmedMonths.add(m);
   lineage.at(-1)[6]=p2.reviewed_at;
   lineage.at(-1)[7]="EU Annex I first-listings: original act and consolidated amendment chronology; evidence reports/block0051/eu_two_cell_review.json";
 }
 const sep=JSON.parse(inputs.euSep2022Review);
 assert(sep.id==="eu_2022_sep_first_listings_v1"&&sep.code==="SANCTION_ADD"&&sep.period==="2022-09"&&sep.value===3&&sep.unit===legal.unit&&sep.status===legalStatus,"September legal review identity");
 assert(sep.sources.length===2&&sep.sources[0].act==="2022/1446"&&sep.sources[0].action==="add"&&sep.sources[0].persons===3&&sep.sources[0].entities===0&&sep.sources[1].act==="2022/1529"&&sep.sources[1].action==="amend_delete_only"&&sep.sources[1].persons_added===0&&sep.sources[1].entities_added===0,"September legal source inventory");
 assert(!legal.monthly.has(sep.period),"September cell must be new");
 add(legal,sep.period,sep.value,sep.sources[0].url,legalStatus);
 legal.confirmedMonths.add(sep.period);
 lineage.at(-1)[6]=sep.reviewed_at;
 lineage.at(-1)[7]="EU first-listing legal review: 2022/1446 adds three persons; 2022/1529 amends/deletes only; see reports/block0051/eu_2022_sep_review.json";
 const p21q2=JSON.parse(inputs.eu2021Q2Review);
 assert(p21q2.code==="SANCTION_ADD"&&p21q2.period==="2021-Q2"&&p21q2.value===0&&p21q2.unit===legal.unit&&p21q2.status===legalStatus,"2021 Q2 legal scope");
 assert(JSON.stringify(p21q2.months)===JSON.stringify({"2021-04":0,"2021-05":0,"2021-06":0}),"2021 Q2 complete months");
 assert(p21q2.source.includes("eur-lex.europa.eu")&&p21q2.chronology.includes("2021/446")&&p21q2.chronology.includes("2021/1464"),"2021 Q2 amendment chronology");
 for(const [m,v] of Object.entries(p21q2.months)){
   assert(!legal.monthly.has(m),"2021 Q2 duplicate");
   add(legal,m,v,p21q2.source,legalStatus);
   legal.confirmedMonths.add(m);
   lineage.at(-1)[6]=p21q2.review_date;
   lineage.at(-1)[7]="No Annex I amendment between March 2021/446 and September 2021/1464; reviewed scope reports/block0051/eu_2021_q2_review.json";
 }
 const p21q3=JSON.parse(inputs.eu2021Q3Review);
 assert(p21q3.code==="SANCTION_ADD"&&p21q3.period==="2021-Q3"&&p21q3.value===0&&p21q3.unit===legal.unit&&p21q3.status===legalStatus,"2021 Q3 legal scope");
 assert(JSON.stringify(p21q3.months)===JSON.stringify({"2021-07":0,"2021-08":0,"2021-09":0}),"2021 Q3 complete months");
 assert(p21q3.source.includes("eur-lex.europa.eu")&&p21q3.amendment.includes("32021R1464")&&p21q3.chronology.includes("19 individuals and 6 entities"),"2021 Q3 amendment-only evidence");
 for(const [m,v] of Object.entries(p21q3.months)){
   assert(!legal.monthly.has(m),"2021 Q3 duplicate");
   add(legal,m,v,p21q3.source,legalStatus);
   legal.confirmedMonths.add(m);
   lineage.at(-1)[6]=p21q3.review_date;
   lineage.at(-1)[7]="2021/1464 only updates 19 persons and six entities; no Q3 first listings; reviewed scope reports/block0051/eu_2021_q3_review.json";
 }
 const p21=JSON.parse(inputs.eu2021Q4Review);
 assert(p21.code==="SANCTION_ADD"&&p21.period==="2021-Q4"&&p21.value===11&&p21.unit===legal.unit&&p21.status===legalStatus,"2021 Q4 legal review scope");
 assert(JSON.stringify(p21.months)===JSON.stringify({"2021-10":8,"2021-11":0,"2021-12":3}),"2021 Q4 months");
 assert(p21.acts.length===2&&p21.acts[0].regulation==="2021/1791"&&p21.acts[0].new_people===8&&p21.acts[1].regulation==="2021/2193"&&p21.acts[1].new_people===3,"2021 original acts");
 assert(p21.chronology_sources.length===3&&p21.november_zero_basis.length>80,"2021 complete quarter chronology");
 for(const [m,v] of Object.entries(p21.months)){
   assert(!legal.monthly.has(m),"2021 duplicate legal month");
   add(legal,m,v,v===8?p21.acts[0].source:v===3?p21.acts[1].source:p21.chronology_sources[1],legalStatus);
   legal.confirmedMonths.add(m);
   lineage.at(-1)[6]=p21.snapshot_date;
   lineage.at(-1)[7]="EU original regulations 2021/1791 and 2021/2193; no intervening November addition in Annex I chronology; reviewed scope reports/block0051/eu_2021_q4_review.json";
 }
 const brazil=series.get("EXPORT"), brPassport=JSON.parse(inputs.brazilFobPassport), brRows=parse(inputs.brazilFobMonthly);
 assert(brPassport.code==="EXPORT"&&brPassport.unit===brazil.unit&&brPassport.confirmed_cells===0&&brPassport.monthly_rows===330&&brPassport.calendar_cells===130,"Brazil restricted admission");
 assert(catalog.find(r=>r.code==="EXPORT").meaning.includes("FOB"),"catalog FOB definition");
 brazil.geo=brPassport.geography;brazil.status=brPassport.source_status;brazil.source="Comex Stat (Brazil): reported import from Russian origin, FOB; mirror research estimate, not RF declaration; 1993–1996 historical NBM and 1997–2026-11 general customs series; 1991–1992 absent; not national exports";
 assert(brRows.length===330,"Brazil monthly cardinality");
 for(const r of brRows){assert(r.reporter==="Brazil"&&r.origin==="Russia"&&r.flow==="import"&&r.valuation==="FOB"&&r.source_sha256===brPassport.raw_sha256&&/^\d+$/.test(r.value_usd)&&Number.isSafeInteger(+r.value_usd)&&r.period>="1997-01"&&r.period<="2026-11"&&!r.period.endsWith("-12"),"Brazil source passport or scope");
   add(brazil,r.period,Number(r.value_usd)/1000,brPassport.source_url);
   lineage.at(-1)[7]="Brazil-origin attribution for imports from RF; mirror FOB research estimate; original release vintage not established; passport brazil_fob_admission_0124/passport.json";
 }
 const decPassport=JSON.parse(inputs.brazilDecemberPassport), decRows=parse(inputs.brazilDecemberMonthly);
 assert(decPassport.code==="EXPORT"&&decPassport.geography===brazil.geo&&decPassport.unit===brazil.unit&&decPassport.confirmed_cells===0&&decRows.length===29,"December admission scope");
 for(const [i,r] of decRows.entries()){
   assert(r.period===month(1997+i,12)&&r.reporter==="Brazil"&&r.origin==="Russia"&&r.flow==="import"&&r.valuation==="FOB"&&r.source_sha256===decPassport.december_raw_sha256&&/^\d+$/.test(r.value_usd)&&Number.isSafeInteger(+r.value_usd),"December exact source");
   add(brazil,r.period,Number(r.value_usd)/1000,brPassport.source_url);
   lineage.at(-1)[6]="2026-12-15";lineage.at(-1)[7]="Complementary December snapshot; mirror FOB research estimate; see brazil_december_admission_0126/passport.json";
 }
 const histRows=parse(inputs.brazilHistoricalMonthly),histHashes={"1993":"45df32569feb3ea7a322924fde3b04610bbbe5e2247637400d65c10cda3cd340","1994":"071bbfd4f2a91494fc422f4baec37d352ed39d85dfbd3be6f1edbabd2e2a02cb","1995":"19f4a27cc7876971267c2c873d5ee8731a85f0869e26dce4ed3767498aae47f0","1996":"327916b37fbfd7bd79817048518b61254fa068bdd01a014c990e57b2762dab39"};
 assert(histRows.length===48,"Brazil historical scope");
 for(const [i,r] of histRows.entries()){
   assert(r.period===month(1993+Math.floor(i/12),i%12+1)&&r.reporter==="Brazil"&&r.origin==="Russia"&&r.flow==="import"&&r.valuation==="FOB"&&r.source_sha256===histHashes[r.period.slice(0,4)]&&r.source_url==="https://api-comexstat.mdic.gov.br/historical-data?language=pt"&&/^\d+$/.test(r.value_usd)&&Number.isSafeInteger(+r.value_usd),"Brazil historical source");
   add(brazil,r.period,Number(r.value_usd)/1000,r.source_url);
   lineage.at(-1)[6]="2026-12-15";lineage.at(-1)[7]="Historical NBM customs archive; explicit Russian origin and FOB USD; mirror research estimate; pre-SISCOMEX boundary, not national exports; see reports/block0051/brazil_historical_admission/passport.json";
 }
 // Approved additive packages are replayed from pinned evidence on every canonical rebuild.
 const reviewed=JSON.parse(execFileSync("python3",["scripts/admission_queue/queue.py","export"],{encoding:"utf8",maxBuffer:8*1024*1024}));
 const reviewedCodes=new Set();
 for(const r of reviewed){
   const t=series.get(r.code);
   assert(t&&t.layer==="catalog"&&t.freq==="M"&&t.geo===r.geography&&t.unit===r.unit&&r.status==="research_estimate_reviewed_additive","reviewed queue scope");
   if(!reviewedCodes.has(r.code)){
     assert(t.monthly.size===0&&t.status==="no_admitted_observation","queue cannot override specialized series");
     reviewedCodes.add(r.code);t.status=r.status;t.source="Reviewed additive source package; see lineage for pinned passport; not strict confirmation";
   }
   add(t,r.period,Number(r.value),r.source_url,r.status);
   lineage.at(-1)[6]=r.snapshot_date;
   lineage.at(-1)[7]="Reviewed package "+r.id+"; passport "+r.passport+" sha256="+r.passport_sha256+"; historical vintages not established";
 }
 const ux=newSeries("US_RU_EXPORT_MIRROR","Дзеркальний експорт РФ до США","США","млн дол. США","M","auxiliary","sum","partner_customs_snapshot","US Census; general imports, customs value, not exact FOB");
 const ui=newSeries("US_RU_IMPORT_MIRROR","Дзеркальний імпорт РФ із США","США","млн дол. США","M","auxiliary","sum","partner_customs_snapshot","US Census; exports FAS, not exact CIF");
 for(const k of ["usEarly","usLate"])for(const r of parse(inputs[k])){add(ux,r.period,Number(r.us_imports_from_ru_million_usd),"https://www.census.gov/foreign-trade/balance/c4621.html");add(ui,r.period,Number(r.us_exports_to_ru_million_usd),"https://www.census.gov/foreign-trade/balance/c4621.html")}
 const b=newSeries("BRENT","Ціна Brent, зовнішній чинник","Світ","дол. США/барель","M","auxiliary","mean","market_benchmark_snapshot","EIA Brent spot; not realized Russian price");
 for(const r of parse(inputs.brent))add(b,r.period,Number(r.brent_usd_per_barrel),"https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?f=M&n=PET&s=RBRTE");
 for(const [direction,code,label] of [["FROM_RU","IN_RU_EXPORT_MIRROR","Дзеркальний експорт РФ до Індії"],["TO_RU","IN_RU_IMPORT_MIRROR","Дзеркальний імпорт РФ з Індії"]]){const s=newSeries(code,label,"Індія","млн дол. США","M","auxiliary","sum","pending_source_audit","DGCI&S through Know More India; base of valuation needs review");for(const r of parse(inputs.mirror).filter(r=>r.reporter==="IN"&&r.series===direction))add(s,r.period,Number(r.value)/1e6,r.url)}
 for(const [kind,code,label] of [["lng","EU_RU_LNG","ЗПГ РФ до ЄС-27"],["pipe","EU_RU_PIPE","Трубопровідний газ РФ до ЄС-27"]]){const s=newSeries(code,label,"ЄС-27","млн м³","M","auxiliary","sum","pending_source_audit","Bruegel route series; not total gas production");for(const r of parse(inputs.routes).filter(r=>r.series===kind))add(s,r.period,Number(r.value),r.url)}
 const oil=newSeries("IEA_CRUDE_RATE","Оцінка видобутку сирої нафти МЕА","РФ","млн барелів/добу","M","auxiliary","mean","publisher_estimate_pending_upstream_audit","IEA OMR; excludes condensates; rate not mass; preserve publication vintage");
 const vintages=parse(inputs.iea),latest=new Map(),uniqueV=new Set();for(const r of vintages){const k=r.period+"|"+r.publication_month;assert(!uniqueV.has(k)&&r.publication_month>r.period&&Number(r.crude_million_barrels_per_day)>0,"oil vintage invalid");uniqueV.add(k);if(!latest.has(r.period)||latest.get(r.period).publication_month<r.publication_month)latest.set(r.period,r)}
 for(const [p,r] of latest){add(oil,p,Number(r.crude_million_barrels_per_day),r.source);lineage.at(-1)[7]="publication month "+r.publication_month+"; latest of captured revisions; not mass"}
 const romir=newSeries("ROMIR_FMCG_INDEX","Індекс цін товарів повсякденного попиту Ромір","РФ, панель покупців","січень 2019=100","M","auxiliary","mean","private_panel_not_national_CPI","Private purchase panel; source transcription from prior checkpoint; method change 2023");
 for(const r of parse(inputs.romir)){add(romir,r.period,Number(r.index_jan2019_100),r.source);lineage.at(-1)[7]="published "+(r.publication_date||"date unknown")+"; FMCG only"}
 assert(oil.monthly.size===11&&romir.monthly.size===15,"new auxiliary coverage");
 for(const r of parse(inputs.grain))quarantine.push(["GRAIN",r.year,r.IKAR_Mt,"млн т",r.url,"not_admitted",`status=${r.status}; weight=${r.weight}; territory=${r.territory}; crops=${r.crops}`]);
 for(const r of parse(inputs.audited))quarantine.push([r.code,r.period,r.value,r.unit,r.url,r.status,r.explanation]);
 function expected(s,p){if(s.freq==="M")return true;if(s.freq==="Q")return p.includes("Q")||Number(p.slice(5))%3===0;return p.endsWith("-Q4")||p.endsWith("-12")}
 for(const s of series.values())for(const p of grid){if(!expected(s,p))continue;if(p.includes("Q")){const y=Number(p.slice(0,4)),q=Number(p.at(-1)),ms=[1,2,3].map(i=>s.monthly.get(month(y,3*(q-1)+i)));if(ms.every(finite))s.cells.set(p,s.agg==="mean"?mean(ms):sum(ms))}else if(s.monthly.has(p))s.cells.set(p,s.monthly.get(p))}
 assert(brazil.monthly.size===407&&brazil.cells.size===175,"Brazil full-period coverage");assert(steel.monthly.size===418,"steel monthly count");assert(steel.cells.size===178&&steel.cells.get(q4Steel.period)===q4Steel.value,"steel coverage");assert(legal.cells.size===33&&legal.cells.get("2022-09")===3&&legal.cells.get("2021-Q1")===0&&legal.cells.get("2022-01")===0&&legal.cells.get("2021-Q2")===0&&legal.cells.get("2021-Q3")===0&&legal.cells.get("2021-Q4")===11&&Object.entries(p20.quarters).every(([p,n])=>legal.cells.get(p)===n)&&Object.entries(p18.quarters).every(([p,n])=>legal.cells.get(p)===n)&&legal.cells.get("2015-Q1")===28&&["2015-Q2","2015-Q3","2015-Q4"].every(p=>legal.cells.get(p)===0)&&legal.cells.get("2014-Q1")===33&&legal.cells.get("2014-Q2")===30&&legal.cells.get("2014-Q4")===18,"EU quarter coverage");assert(ux.cells.size===178&&ui.cells.size===178&&b.cells.size===183,"aux coverage");
 const factHead=["code","indicator","geography","unit","frequency","status","expected","filled","filled_pct","confirmed",...grid];
 function factRow(s){const exp=grid.filter(p=>expected(s,p)),n=s.cells.size;gaps.push([s.code,s.layer,s.geo,s.freq,exp.length,n,exp.length-n,s.status,exp.filter(p=>!s.cells.has(p)).join(";"),s.source]);const confirmed=[...s.cells.keys()].filter(p=>{if(!p.includes("Q"))return s.confirmedMonths.has(p);const y=Number(p.slice(0,4)),q=Number(p.at(-1));return [1,2,3].every(i=>s.confirmedMonths.has(month(y,3*(q-1)+i)))}).length;return [s.code,s.label,s.geo,s.unit,s.freq,s.status,exp.length,n,100*n/exp.length,confirmed,...grid.map(p=>s.cells.get(p)??"")]}
 const primary=[],aux=[];for(const s of series.values())(s.layer==="catalog"?primary:aux).push(factRow(s));
 // Keep the pre-admission forecast sample. The 2002 addition is Table 1 research only.
 const trainingStart=s=>s.code==="STEEL"?"2003-01":s.code==="EXPORT"?"1997-01":"1991-01";
 // Model definitions. All candidates trained only on data strictly before target; no vintage claim.
 const defs=[["academic","last"],["academic","mean3"],["academic","mean6"],["academic","seasonal12"],["academic","ar1"],["experimental","median6"],["experimental","damped_trend"],["experimental","analog6"]];
 function pred(x,h,m){assert(x.length>=24,"short training");let a=[];if(m==="last")a=Array(h).fill(x.at(-1));else if(m==="mean3"||m==="mean6")a=Array(h).fill(mean(x.slice(-Number(m.slice(4)))));else if(m==="seasonal12")a=Array.from({length:h},(_,i)=>x[x.length-12+i]);else if(m==="median6"){const t=x.slice(-6).sort((a,b)=>a-b);a=Array(h).fill((t[2]+t[3])/2)}else if(m==="damped_trend"){const level=mean(x.slice(-3)),trend=(level-mean(x.slice(-6,-3)))/3;let s=0;for(let i=1;i<=h;i++){s+=.8**i;a.push(level+s*trend)}}else if(m==="ar1"){const u=x.slice(0,-1),v=x.slice(1),um=mean(u),vm=mean(v),den=sum(u.map(z=>(z-um)**2)),phi=den?Math.max(-.98,Math.min(.98,sum(u.map((z,i)=>(z-um)*(v[i]-vm)))/den)):0,intercept=vm-phi*um;let y=x.at(-1);for(let i=0;i<h;i++){y=intercept+phi*y;a.push(y)}}else if(m==="analog6"){const target=x.slice(-6),scale=Math.max(mean(target.map(Math.abs)),1e-9),c=[];for(let k=6;k+h<=x.length-6;k++){const window=x.slice(k-6,k),distance=mean(window.map((z,i)=>((z-target[i])/scale)**2));c.push([distance,k])}c.sort((a,b)=>a[0]-b[0]||a[1]-b[1]);const top=c.slice(0,3);assert(top.length===3,"not enough analogs");a=Array.from({length:h},(_,i)=>mean(top.map(t=>x[t[1]+i])))}else throw Error(m);assert(a.length===h&&a.every(finite),"bad model "+m);return a.map(v=>Math.max(0,v))}
 function evalModel(s,starts,h,m){const rows=[];for(const start of starts){const x=[];for(let p=next(start,-1);s.monthly.has(p)&&p>=trainingStart(s);p=next(p,-1))x.unshift(s.monthly.get(p));if(x.length<24)return null;const future=Array.from({length:h},(_,j)=>next(start,j));if(!future.every(p=>s.monthly.has(p)))return null;const f=pred(x,h,m);for(let j=0;j<h;j++)rows.push({start,p:future[j],actual:s.monthly.get(future[j]),pred:f[j]})}return rows}
 const metrics=rows=>{const e=rows.map(r=>r.actual-r.pred),den=sum(rows.map(r=>Math.abs(r.actual)));return {n:rows.length,mae:mean(e.map(Math.abs)),rmse:Math.sqrt(mean(e.map(v=>v*v))),wape:den?100*sum(e.map(Math.abs))/den:null,bias:mean(e)}};
 const futureRows=[],compare=[],analysis=[],modelStats=[];let forecasts=0,blocked=0,checks=0;
 for(const s of series.values())for(const h of [3,6]){const isEligible=["STEEL","EXPORT","US_RU_EXPORT_MIRROR","US_RU_IMPORT_MIRROR","BRENT"].includes(s.code);if(!isEligible){let reason=s.monthly.size?"insufficient contiguous history / source audit pending":"no admitted observations at matching definition";futureRows.push([s.code,s.layer,s.geo,s.unit,h,"","","","","","","","blocked",reason]);compare.push([s.code,s.layer,s.geo,s.unit,h,"","","","","","","","blocked: "+reason]);analysis.push([s.code,s.layer,s.geo,s.unit,h,"","","","","","","","","","blocked",reason,"no causal attribution"]);blocked++;continue}
 const validation=Array.from({length:12/h},(_,j)=>month(2024,1+j*h)),test=Array.from({length:18/h},(_,j)=>next("2025-01",j*h));
 const candidates=defs.map(([family,m])=>{const v=evalModel(s,validation,h,m),t=evalModel(s,test,h,m);assert(v&&t,"missing evaluation "+s.code);return {family,m,v,t,vm:metrics(v),tm:metrics(t)}});
 for(const family of ["academic","experimental"]){const group=candidates.filter(c=>c.family===family).sort((a,b)=>a.vm.mae-b.vm.mae||a.m.localeCompare(b.m));const winner=group[0];for(const c of group){modelStats.push([s.code,h,family,c.m,c.m===winner.m,c.vm.n,c.vm.mae,c.tm.n,c.tm.mae,c.tm.rmse,c.tm.wape,c.tm.bias]);assert(c.vm.n===12&&c.tm.n===18,"split size");checks++}
 const last=[...s.monthly.keys()].sort().at(-1),x=[];for(let p=last;s.monthly.has(p)&&p>=trainingStart(s);p=next(p,-1))x.unshift(s.monthly.get(p));const f=pred(x,h,winner.m),central=s.agg==="mean"?mean(f):sum(f);const residuals=test.map(start=>{const e=winner.t.filter(r=>r.start===start).map(r=>r.actual-r.pred);return s.agg==="mean"?mean(e):sum(e)});const low=Math.max(0,central+Math.min(...residuals)),high=Math.max(0,central+Math.max(...residuals));
 for(let k=0;k<h;k++){futureRows.push([s.code,s.layer,s.geo,s.unit,h,family,winner.m,last,next(last,k+1),f[k],central,`${round(low)}..${round(high)}`,"retrospective_model_demo","historical vintages unavailable; range is historical errors, not probability interval"])}
 for(const r of winner.t){assert(ord(r.p)>=ord(r.start)&&ord(r.p)<ord(r.start)+h,"target alignment");compare.push([s.code,s.layer,s.geo,s.unit,h,family,winner.m,next(r.start,-1),r.p,r.actual,r.pred,r.actual-r.pred,"retrospective_holdout"]);checks++}
 const base=candidates.find(c=>c.m==="last").tm.mae,skill=base?100*(1-winner.tm.mae/base):null,diagnosis=[winner.tm.wape===null?"undefined relative error":winner.tm.wape>30?"large relative error":"relative error below 30% (not acceptance threshold)",winner.tm.bias>0?"underforecast on average":winner.tm.bias<0?"overforecast on average":"no mean signed error",skill!==null&&skill<0?"worse than last observation":"not worse than last observation"].join("; ");
 analysis.push([s.code,s.layer,s.geo,s.unit,h,family,winner.m,winner.vm.mae,winner.tm.n,winner.tm.mae,winner.tm.rmse,winner.tm.wape,winner.tm.bias,skill,"retrospective_only",diagnosis,"causal factors not established; source revisions and shocks may matter"]);forecasts++;
 }}
 assert(primary.length===38&&aux.length===9,"series count");assert(forecasts===20&&blocked===84,"forecast coverage");assert(compare.filter(r=>r.at(-1)==="retrospective_holdout").length===360,"holdout count");
 const result={
 "table1.csv":csv(factHead,primary),
 "table1_auxiliary.csv":csv(factHead,aux),
 "table2.csv":csv(["code","layer","geography","unit","horizon_months","model_family","model","last_observed_period","forecast_period","forecast","horizon_aggregate","empirical_range_aggregate","status","limitation"],futureRows),
 "table3.csv":csv(["code","layer","geography","unit","horizon_months","model_family","model","last_training_period","target_period","actual","prediction","error_actual_minus_prediction","status_or_reason"],compare),
 "table4.csv":csv(["code","layer","geography","unit","horizon_months","model_family","model","validation_mae","holdout_n","holdout_mae","holdout_rmse","holdout_wape_pct","holdout_bias","skill_vs_last_pct","status","error_diagnostic","causal_attribution"],analysis),
 "model_candidates.csv":csv(["code","horizon_months","family","model","selected_on_validation","validation_n","validation_mae","holdout_n","holdout_mae","holdout_rmse","holdout_wape_pct","holdout_bias"],modelStats),
 "gaps.csv":csv(["code","layer","geography","frequency","expected","filled","missing","status","missing_periods","source_or_candidate"],gaps),
 "quarantine.csv":csv(["code","period","value","unit","source","status","reason"],quarantine),
 "lineage.csv":csv(["code","period","value","unit","source","status","snapshot_date","vintage_warning"],lineage),
 "summary.json":JSON.stringify({catalog_indicators:38,calendar_periods:183,catalog_nonempty:primary.filter(r=>r[7]>0).length,catalog_cells:sum(primary.map(r=>r[7])),catalog_expected:sum(primary.map(r=>r[6])),confirmed_cells:sum(primary.map(r=>r[9])),auxiliary_series:aux.length,auxiliary_cells:sum(aux.map(r=>r[7])),steel_months:steel.monthly.size,steel_periods:steel.cells.size,forecast_series:5,core_forecast_series:2,forecast_model_horizon_pairs:forecasts,blocked_series_horizons:blocked,holdout_prediction_rows:360,model_candidate_rows:modelStats.length,lineage_rows:lineage.length,quarantined_rows:quarantine.length,executed_assertion_counter:checks,strict_real_time_forecast:false,source_independence_not_reconfirmed:true},null,2)+"\n"
 };
 return result;
}
const result=build(inputs);mkdirSync('reports/block0051',{recursive:true});for(const [name,data] of Object.entries(result))writeFileSync('reports/block0051/'+name,data);console.log(result['summary.json']);
