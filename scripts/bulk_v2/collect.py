"""Collect the ten job manifests, validate small datasets and persist a run snapshot.
Raw XML/PDF/HTML stays in GitHub Actions artifacts; no core-model admission.
"""
import csv, json, os, pathlib, shutil, hashlib, re
from collections import Counter
from xml.etree import ElementTree as ET

sources = ['census','brent','comtrade_china','comtrade_india','comtrade_other','comext','ofac','eu_fsf','levada','usda']
root = pathlib.Path('collected')
run = os.environ['GITHUB_RUN_ID']
attempt = os.environ.get('GITHUB_RUN_ATTEMPT','1')
assert run.isdigit() and attempt.isdigit()
out = pathlib.Path('data/bulk_ingest/runs') / (run + '-' + attempt)
out.mkdir(parents=True, exist_ok=False)
summary = {'run_id':run, 'attempt':attempt, 'sources':[], 'admitted_core_cells':0}
def save_json(p, v):
    p.write_text(json.dumps(v, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
def write_csv(p, headers, rows):
    with p.open('w', encoding='utf-8', newline='') as f:
        w=csv.writer(f);w.writerow(headers);w.writerows(rows)
def eurostat(raw, dest):
    j=json.loads(raw.read_text())
    ids=j['id']; sizes=j['size']; vals=j['value']
    assert len(ids)==len(sizes) and set(ids)=={'freq','reporter','partner','product','flow','indicators','time'}, ids
    categories=[]
    for dim,n in zip(ids,sizes):
        cat=j['dimension'][dim]['category']; idx=cat['index']
        labels=sorted(idx,key=idx.get) if isinstance(idx,dict) else idx
        assert len(labels)==n
        categories.append(labels)
    rows=[]
    for pos,val in (vals.items() if isinstance(vals,dict) else enumerate(vals)):
        if val is None: continue
        assert isinstance(val,(int,float)) and not isinstance(val,bool) and val>=0
        k=int(pos); coordinates={}
        for dim,size,labels in reversed(list(zip(ids,sizes,categories))):
            coordinates[dim]=labels[k%size]; k//=size
        assert k==0 and coordinates['freq']=='M' and coordinates['reporter']=='EU27_2020' and coordinates['partner']=='RU' and coordinates['product']=='TOTAL'
        assert coordinates['flow'] in ('1','2') and coordinates['indicators']=='VALUE_IN_EUROS'
        assert re.fullmatch(r'\d{4}-\d{2}',coordinates['time'])
        rows.append([coordinates['time'],coordinates['flow'],val])
    assert rows and len({tuple(r[:2]) for r in rows})==len(rows)
    rows.sort()
    write_csv(dest/'data.csv',['period','eurostat_flow_code','value_eur'],rows)
    save_json(dest/'dimensions.json',j['dimension'])
    return len(rows)
def xml_counts(raw,dest,kind):
    # Only publish counts by explicit programme/legal regulation, never names.
    tree=ET.parse(raw); el=tree.getroot()
    def local(tag): return tag.rsplit('}',1)[-1]
    counts=Counter(); unique=set()
    if kind=='ofac':
        for e in el.iter():
            if local(e.tag)!='sdnEntry': continue
            uid=next((c.text for c in e if local(c.tag)=='uid'),None)
            assert uid and uid not in unique
            unique.add(uid)
            programs={c.text for c in e.iter() if local(c.tag)=='program' and c.text}
            for p in programs:counts[p]+=1
    else:
        for e in el.iter():
            if local(e.tag)!='sanctionEntity':continue
            uid=e.attrib.get('euReferenceNumber') or e.attrib.get('logicalId')
            assert uid and uid not in unique
            unique.add(uid)
            regulations={c.attrib.get('numberTitle','') for c in e if local(c.tag)=='regulation'}
            for p in regulations:
                if p:counts[p]+=1
    assert unique and counts, 'unexpected sanctions XML structure'
    write_csv(dest/'program_counts.csv',['programme_or_regulation','current_list_entries'],sorted(counts.items()))
    save_json(dest/'list_scope.json',{'entries':len(unique),'distinct_codes':len(counts),'scope':'all programmes, current snapshot only; overlapping programmes not summed; not historical Russia-only count'})
    return len(counts)
for source in sources:
    folder=root/('bulk-'+source)
    dest=out/source
    dest.mkdir()
    m=folder/'manifest.json'
    if not m.exists():
        summary['sources'].append({'source':source,'status':'missing_manifest','normalized_rows':0})
        continue
    record=json.loads(m.read_text())
    assert record['source']==source
    # Verify every saved raw file against the producer manifest before normalizing.
    for req in record.get('requests',[]):
        if 'raw' not in req:continue
        p=folder/req['raw']
        assert p.parent==folder and p.is_file()
        assert hashlib.sha256(p.read_bytes()).hexdigest()==req['sha256'], 'raw checksum mismatch'
        # Never persist expiring signed query strings.
        if 'final_url' in req:req['final_url']=req['final_url'].split('?',1)[0]
    try:
        data=folder/'data.csv'
        if data.exists():
            with data.open(newline='',encoding='utf-8') as f: n=sum(1 for _ in csv.reader(f))-1
            assert n==record['normalized_rows'] and n>0
            shutil.copyfile(data,dest/'data.csv')
        if record['status']=='raw_downloaded':
            if source=='comext':
                raw=folder/'raw.json'
                record['normalized_rows']=eurostat(raw,dest)
                shutil.copyfile(raw,dest/'raw.json')
                record['status']='parsed'
            elif source in ('ofac','eu_fsf'):
                record['derived_program_rows']=xml_counts(folder/'raw.xml',dest,source)
    except (ValueError,KeyError,AssertionError,ET.ParseError) as e:
        record['normalization_error']=str(e)
    save_json(dest/'manifest.json',record)
    summary['sources'].append({'source':source,'status':record['status'],'normalized_rows':record.get('normalized_rows',0),'derived_program_rows':record.get('derived_program_rows',0),'normalization_error':record.get('normalization_error'),'error':record.get('error')})
summary['normalized_rows']=sum(x['normalized_rows'] for x in summary['sources'])
save_json(out/'summary.json',summary)
print(json.dumps(summary,ensure_ascii=False,indent=2))
print('PERSIST_PATH='+str(out))
