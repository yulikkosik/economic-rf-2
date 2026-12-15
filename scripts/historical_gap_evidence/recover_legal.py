import pathlib,hashlib,json,subprocess,re,sys,xml.etree.ElementTree as ET,csv
from collections import Counter
from datetime import datetime
task=sys.argv[1];p=pathlib.Path("saved/source.pdf");out=pathlib.Path("legal-output");out.mkdir()
raw=p.read_bytes();assert raw.startswith(b"%PDF-")
digest=hashlib.sha256(raw).hexdigest()
subprocess.run(["pdftotext","-layout",str(p),str(out/"source.txt")],check=True)
subprocess.run(["pdftotext","-bbox",str(p),str(out/"bbox.html")],check=True)
pages=ET.parse(out/"bbox.html").getroot().findall(".//{*}page")
r={"task":task,"sha256":digest,"pages":len(pages),"network_source_requests":0,"core_admissions":0,"source_run":49635557188}
if task=="eu269":
    assert len(pages)==42
    ords=[];dates=[];names=[]
    for i,page in enumerate(pages):
        if not 10<=i<=39:continue
        w,h=float(page.attrib["width"]),float(page.attrib["height"])
        for word in page.findall(".//{*}word"):
            x=float(word.attrib["xMin"])/w;y=float(word.attrib["yMin"])/h;s=word.text or ""
            if not .10<y<.97:continue
            yy=i+y
            if .175<x<.225 and re.fullmatch(r"\d{1,3}\.",s):ords.append((int(s[:-1]),yy,i+1))
            if .798<x<.90 and re.fullmatch(r"\d{1,2}\.\d{1,2}\.2014",s):dates.append((yy,datetime.strptime(s,"%d.%m.%Y").date().isoformat()))
            if .225<x<.378:names.append((yy,x,s))
    ords.sort(key=lambda a:a[1]);rows=[];issues=[]
    if [a[0] for a in ords]!=list(range(1,161)):issues.append("ordinal sequence not exact 1..160")
    for k,(n,y,page) in enumerate(ords):
        end=ords[k+1][1] if k+1<len(ords) else 40
        ds=[d for yy,d in dates if y-.004<=yy<end-.004]
        name=" ".join(s for yy,x,s in sorted(names,key=lambda a:(round(a[0],3),a[1])) if y-.004<=yy<end-.004 and s!="Name")
        if len(ds)!=1 or not name:issues.append(f"row {n}: {len(ds)} dates or missing name");continue
        rows.append({"ordinal":n,"name_column":name,"listing_date":ds[0],"page":page,"source_sha256":digest})
    if len(dates)!=160:issues.append("date count != 160")
    if rows:
        with (out/"annex_rows.csv").open("w",newline="",encoding="utf-8") as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    r.update(status="snapshot_parsed_review_required" if not issues and len(rows)==160 else "partial_review_required",ordinals=len(ords),dates=len(dates),rows=len(rows),issues=issues,by_listing_date=dict(sorted(Counter(x["listing_date"] for x in rows).items())),scope="Consolidated stock 29 Nov 2014; not complete first-listing flow; removals and cross-regime identities unresolved.")
else:
    assert len(pages)==23
    r.update(status="sector_snapshot_review_required",visual_counts={"III":5,"IV":9,"V":3,"VI":3},scope="20 named sectoral positions on 6 Dec 2014, not unique first listings.")
for page in ([11,20,30,40] if task=="eu269" else [20,21,22,23]):
    subprocess.run(["pdftoppm","-f",str(page),"-l",str(page),"-r","120","-png","-singlefile",str(p),str(out/f"page-{page}")],check=True)
(out/"result.json").write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n");print(json.dumps(r,ensure_ascii=False))
