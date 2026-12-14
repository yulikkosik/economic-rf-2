// Run from repository root with Node 18+ and Git. Standalone regression test of published source snapshots.
import {execFileSync} from 'node:child_process';
const names=["eu_269_annex_2014_ranges.csv","eu_packages_2022_2026.csv","eu_269_listing_events.csv"];
const pins={
  "eu_269_annex_2014_ranges.csv": "3221d8108f5fdbb75a4ff2e15b684b4ef5c5a9f0",
  "eu_packages_2022_2026.csv": "e79ea5d0616c07fe8a196d6116bd289d42759d96",
  "eu_269_listing_events.csv": "51a6460bdfed7fe0e1326629770fea481395e917"
};
const inputs=Object.fromEntries(names.map(n=>[n,execFileSync('git',['cat-file','blob',pins[n]],{encoding:'utf8'})]));
function calculate(inputs){
 let checks=0;const ok=(x,m)=>{if(!x)throw Error(m);checks++};
 const parse=n=>{const [head,...rows]=inputs[n].trim().split("\n");const keys=head.split(",");return rows.map(l=>{const a=l.split(",");ok(a.length===keys.length,"width "+n);return Object.fromEntries(keys.map((k,i)=>[k,a[i]]))})};
 const csv=(h,r)=>h+"\n"+r.map(x=>x.join(",")).join("\n")+"\n";
 const legal=parse(names[0]),packages=parse(names[1]),old=parse(names[2]);let cursor=1;const groups=new Map(),entries=[];
 const isint=x=>x!==""&&Number.isSafeInteger(+x)&&+x>=0;
 for(const x of legal){ok(+x.ordinal_first===cursor&&isint(x.ordinal_last)&&+x.ordinal_last>=cursor,"range continuity");ok(["person","entity"].includes(x.subject_type)&&/^2014-\d{2}-\d{2}$/.test(x.listing_date)&&x.source_url.startsWith("https://eur-lex.europa.eu/"),"annex fields");
 for(let n=cursor;n<=+x.ordinal_last;n++){entries.push([n,x.listing_date,x.subject_type,x.source_url]);const a=groups.get(x.listing_date)||[0,0];a[x.subject_type==="person"?0:1]++;groups.set(x.listing_date,a)}
 cursor=+x.ordinal_last+1}
 ok(cursor===161&&entries.length===160,"annex total");ok(new Set(entries.map(x=>x[0])).size===160,"ordinal uniqueness within 2014 snapshot");
 const matches=[];for(const x of old.filter(x=>x.effective_date.startsWith("2014"))){const a=groups.get(x.effective_date);ok(a&&a[0]===+x.persons_added&&a[1]===+x.entities_added,"legal versus announcement "+x.effective_date);matches.push([x.effective_date,a[0],a[1],a[0]+a[1],"matched"])}
 ok(matches.length===9&&groups.size===9,"all old 2014 events matched");
 const monthly=new Map(),seen=new Set();let prior="";
 for(const x of packages){ok(!seen.has(x.package_id)&&x.announcement_date>=prior,"package order/unique");seen.add(x.package_id);prior=x.announcement_date;ok(x.source_url.startsWith("https://www.consilium.europa.eu/"),"source");const m=x.announcement_date.slice(0,7),g=monthly.get(m)||{n:0,known:0,total:0,missing:0,split:0,persons:0,entities:0};g.n++;
 if(x.total===""){ok(x.persons===""&&x.entities==="","missing totals cannot be zero");g.missing++}else{ok(isint(x.total),"integer total");g.known++;g.total+=+x.total;if(x.persons!==""||x.entities!==""){ok(isint(x.persons)&&isint(x.entities)&&+x.persons+ +x.entities===+x.total,"split totals");g.split++;g.persons+=+x.persons;g.entities+=+x.entities}else ok(x.quality==="total_only","missing split")}monthly.set(m,g)}
 const monthRows=[];for(let y=2022;y<=2026;y++)for(let m=1;m<=(y===2026?11:12);m++){const p=`${y}-${String(m).padStart(2,"0")}`,g=monthly.get(p);monthRows.push([p,g?.n??"",g?.known??"",g?.missing??"",g?.known?g.total:"",g&&g.known===g.n&&g.split===g.n?g.persons:"",g&&g.known===g.n&&g.split===g.n?g.entities:"",g?g.missing?"captured_events_with_missing_counts":"captured_events_only":"no_observations_not_zero","announcement_month_not_effective_date","no_cross_package_identity_dedup"])}
 ok(monthRows.length===59,"calendar");ok(monthRows.find(r=>r[0]==="2026-10")[4]===1581,"October reported event counts");ok(monthRows.find(r=>r[0]==="2022-02")[3]===2,"incomplete February");ok(monthRows.find(r=>r[0]==="2022-01")[4]==="","no zero imputation");
 const qmap=new Map();for(const [date,v] of groups){const q=`2014-Q${Math.ceil(+date.slice(5,7)/3)}`,a=qmap.get(q)||[0,0];a[0]+=v[0];a[1]+=v[1];qmap.set(q,a)}
 const quarterRows=[...qmap].map(([q,a])=>[q,a[0],a[1],a[0]+a[1],"legal_annex_entries_as_of_2014-11-29","single_regime_no_cross_regime_dedup"]);ok(quarterRows.map(r=>r[3]).join(",")==="33,30,79,18","quarter controls");
 const observed=monthRows.filter(r=>r[4]!=="").length;
 return {"eu_269_annex_2014_ordinals.csv":csv("annex_ordinal,listing_date,subject_type,source_url",entries),"eu_269_2014_legal_reconciliation.csv":csv("listing_date,persons,entities,total,status",matches),"eu_269_2014_legal_quarters.csv":csv("period,persons,entities,total,scope,limitation",quarterRows),"eu_packages_monthly_2022_2026.csv":csv("period,captured_events,events_with_total,events_missing_total,captured_total,persons_if_all_splits_known,entities_if_all_splits_known,coverage,date_basis,identity_status",monthRows),"eu_sanctions_validation_0068.json":JSON.stringify({checks,legal_annex_entries:entries.length,matched_2014_events:matches.length,package_records:packages.length,package_records_with_total:packages.filter(x=>x.total!=="").length,calendar_months:monthRows.length,months_with_captured_counts:observed,strict_core_admitted_cells:0,source_independence:"EU legal issuer; not Russian statistics",limitation:"ordinal ranges manually transcribed from annex boundaries and reconciled to earlier counts; not name-level cross-regime deduplication"},null,2)+"\n"};
}
function regression(inputs,calculate,names){
const cases=[
["overlapping_ordinal",{...inputs,[names[0]]:inputs[names[0]].replace("22,33,","21,33,")}],
["wrong_final_ordinal",{...inputs,[names[0]]:inputs[names[0]].replace("156,160,","156,159,")}],
["invalid_type",{...inputs,[names[0]]:inputs[names[0]].replace(",person,",",other,")}],
["duplicate_package",{...inputs,[names[1]]:inputs[names[1]]+inputs[names[1]].trim().split("\n").at(-1)+"\n"}],
["wrong_package_total",{...inputs,[names[1]]:inputs[names[1]].replace(",26,1,27,",",26,1,28,")}],
["negative_total",{...inputs,[names[1]]:inputs[names[1]].replace(",26,1,27,",",26,1,-27,")}],
["missing_total_with_known_split",{...inputs,[names[1]]:inputs[names[1]].replace(",26,1,27,",",26,1,,")}],
["wrong_legal_date",{...inputs,[names[0]]:inputs[names[0]].replace("1,21,2014-03-17","1,21,2014-03-18")}]
];let passed=[];for(const [name,mutated] of cases){let error;try{calculate(mutated)}catch(e){error=String(e)}if(!error)throw Error("accepted invalid input "+name);passed.push({name,rejected:true,error})}return passed
}
calculate(inputs);
console.log(JSON.stringify(regression(inputs,calculate,names),null,2));
