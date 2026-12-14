"""Bounded ten-way source expansion. No automatic core admission."""
import csv, hashlib, io, json, math, os, pathlib, re, sys, urllib.parse, urllib.request
from collections import Counter
from datetime import datetime, timezone

PRODUCTS={'total':'TOTAL','crude':'2709','refined':'2710','coal':'2701','lng':'271111','pipe':'271121','machinery':'84'}
YEARS={'ntl2012':2012,'ntl2020':2020,'ntl2025':2025}
def now():return datetime.now(timezone.utc).isoformat()
def need(x,m):
    if not x:raise ValueError(m)
def download(url,dest,cap):
    req=urllib.request.Request(url,headers={'User-Agent':'EconomicRFResearch/1.0'})
    sha=hashlib.sha256();n=0
    with urllib.request.urlopen(req,timeout=60) as resp,dest.open('wb') as f:
        need(urllib.parse.urlsplit(resp.url).scheme=='https','non-HTTPS final URL')
        while True:
            b=resp.read(1024*1024)
            if not b:break
            n+=len(b);need(n<=cap,'size cap')
            f.write(b);sha.update(b)
    need(n>0,'empty')
    return {'source_url':url,'sha256':sha.hexdigest(),'bytes':n,'retrieved':now()}
def writecsv(path,h,rows):
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(h);w.writerows(rows)
def decode(j,product,indicators):
    ids=j['id'];sizes=j['size'];v=j['value']
    need(set(ids)=={'freq','reporter','partner','product','flow','indicators','time'} and len(ids)==len(sizes),'dimensions')
    labels=[]
    for d,n in zip(ids,sizes):
        cat=j['dimension'][d]['category'];idx=cat['index'];a=sorted(idx,key=idx.get) if isinstance(idx,dict) else idx
        need(len(a)==n,'dimension size')
        labels.append(a)
    rows=[]
    for pos,val in (v.items() if isinstance(v,dict) else enumerate(v)):
        if val is None:continue
        need(isinstance(val,(int,float)) and not isinstance(val,bool) and math.isfinite(val) and val>=0,'invalid value')
        k=int(pos);p={}
        for d,n,a in reversed(list(zip(ids,sizes,labels))):p[d]=a[k%n];k//=n
        need(k==0 and p['freq']=='M' and p['reporter']=='EU27_2020' and p['partner']=='RU' and p['product']==product and p['flow'] in ('1','2') and p['indicators'] in indicators,'scope mismatch')
        need(re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',p['time']),'period')
        rows.append([p['time'],p['product'],p['flow'],p['indicators'],val])
    need(rows and len({tuple(r[:4]) for r in rows})==len(rows),'empty or duplicate')
    return sorted(rows)
def trade(id,out,m):
    product=PRODUCTS[id]
    indicators=['VALUE_IN_EUROS'] if id=='total' else ['VALUE_IN_EUROS','QUANTITY_IN_100KG']
    q=[('lang','EN'),('freq','M'),('reporter','EU27_2020'),('partner','RU'),('product',product),('flow','1'),('flow','2'),*[('indicators',x) for x in indicators],('sinceTimePeriod','1992-01')]
    url='https://ec.europa.eu/eurostat/api/comext/dissemination/statistics/1.0/data/DS-045409?'+urllib.parse.urlencode(q)
    raw=out/'raw.json';m.update(download(url,raw,25000000))
    j=json.loads(raw.read_text());rows=decode(j,product,indicators)
    writecsv(out/'data.csv',['period','product','flow','indicator','value'],rows)
    (out/'dimensions.json').write_text(json.dumps(j['dimension'],ensure_ascii=False,indent=2))
    m.update(status='parsed',rows=len(rows),first_period=rows[0][0],last_period=rows[-1][0],scope='EU27 reporting aggregate; partner RU; CIF/FOB on EU side; no Russian valuation conversion')
def satellite(id,out,m):
    y=YEARS[id]; rid=95686+(y-2012)
    url=f'https://datacatalogfiles.worldbank.org/ddh-published/0066940/DR00{rid}/ntl_adm2_monthly_{y}.csv'
    raw=out/'global.csv';m.update(download(url,raw,300000000))
    try:
        with raw.open(newline='',encoding='utf-8-sig') as f:
            reader=csv.DictReader(f);h=reader.fieldnames or [];m['source_columns']=h
            aliases={'iso3','iso3_code','iso3cd','country_iso3','country_code','adm0_iso3','iso_a3','iso3c'}
            country=next((x for x in h if x.lower() in aliases),None)
            need(country is not None,'country code column not identified; inspect source columns')
            total=0;subset=0
            with (out/'data.csv').open('w',newline='',encoding='utf-8') as of:
                w=csv.DictWriter(of,fieldnames=h);w.writeheader()
                for row in reader:
                    total+=1
                    if (row.get(country) or '').upper().strip()=='RUS':w.writerow(row);subset+=1
            need(subset>0 and total>subset,'no Russia subset or unexpected full country file')
            m.update(status='parsed',rows=subset,global_rows=total,country_column=country,scope='NASA Black Marble via World Bank ADM2; no fixed built-up mask; regional subset only')
    finally:
        raw.unlink(missing_ok=True)
def main():
    id=sys.argv[1];need(id in PRODUCTS or id in YEARS,'unknown job')
    out=pathlib.Path('expansion-output')/id;out.mkdir(parents=True,exist_ok=True)
    m={'source':id,'started':now(),'status':'failed','rows':0,'admission':'research only'}
    try:
        (trade if id in PRODUCTS else satellite)(id,out,m)
    except Exception as e:
        m['error']=repr(e)
    finally:
        (out/'global.csv').unlink(missing_ok=True)
        m['finished']=now();(out/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(m,ensure_ascii=False))
    if m['status']!='parsed':sys.exit(1)
if __name__=='__main__':main()
