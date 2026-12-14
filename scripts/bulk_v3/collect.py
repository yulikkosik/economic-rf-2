"""Verify manifests, counts and checksums. Keep original boundaries, units and valuation."""
import csv,hashlib,json,os,pathlib,shutil
from worker import decode,PRODUCTS,YEARS
run=os.environ['GITHUB_RUN_ID'];attempt=os.environ.get('GITHUB_RUN_ATTEMPT','1')
assert run.isdigit() and attempt.isdigit()
out=pathlib.Path('data/bulk_expansion/runs')/(run+'-'+attempt)
out.mkdir(parents=True,exist_ok=False)
summary={'run_id':run,'sources':[],'admitted_core_cells':0}
for source in list(PRODUCTS)+list(YEARS):
    folder=pathlib.Path('collected')/('expansion-'+source)
    dest=out/source;dest.mkdir()
    if not (folder/'manifest.json').exists():
        summary['sources'].append({'source':source,'status':'missing_manifest','rows':0});continue
    m=json.loads((folder/'manifest.json').read_text())
    assert m['source']==source
    if m['status']=='parsed':
        p=folder/'data.csv'
        with p.open(newline='',encoding='utf-8') as f:
            reader=csv.reader(f);head=next(reader);rows=list(reader)
        assert len(rows)==m['rows'] and rows
        if source in PRODUCTS:
            raw=folder/'raw.json'
            assert hashlib.sha256(raw.read_bytes()).hexdigest()==m['sha256']
            j=json.loads(raw.read_text())
            expected=decode(j,PRODUCTS[source],['VALUE_IN_EUROS'] if source=='total' else ['VALUE_IN_EUROS','QUANTITY_IN_100KG'])
            assert len(expected)==len(rows)
            assert all(a[:4]==b[:4] and float(a[4])==float(b[4]) for a,b in zip(rows,expected))
            shutil.copyfile(raw,dest/'raw.json')
            shutil.copyfile(folder/'dimensions.json',dest/'dimensions.json')
        else:
            col=head.index(m['country_column'])
            assert all(r[col].strip().upper()=='RUS' for r in rows)
            m['subset_sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
            m['limitation']='Filtered regional extract; global file checksum recorded by acquisition worker; no national built-up-mask aggregation.'
        shutil.copyfile(p,dest/'data.csv')
    (dest/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2)+'\n')
    summary['sources'].append({k:m[k] for k in ('source','status','rows','error','first_period','last_period','bytes','source_columns') if k in m})
summary['rows']=sum(x['rows'] for x in summary['sources'] if x['status']=='parsed')
(out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(summary,ensure_ascii=False))
