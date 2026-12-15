"""Bounded original archive central-directory inspection; no full download."""
import csv,datetime as dt,hashlib,io,json,pathlib,re,struct,sys,urllib.request,urllib.error,xml.etree.ElementTree as ET
ARCHIVES={"zip1992":(61878016,1680231352,1992),"zip2022":(61858450,2072597804,2022)}
def get(url,cap,range_=None):
    headers={"User-Agent":"EconomicRFResearch/1.0","Accept-Encoding":"identity"}
    if range_:headers["Range"]=range_
    with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=45) as r:
        if range_ and r.status!=206:raise ValueError("range not honored; body not downloaded")
        if r.headers.get("Content-Length") and int(r.headers["Content-Length"])>cap:raise ValueError("size exceeds cap")
        b=r.read(cap+1)
        if len(b)>cap:raise ValueError("response cap")
        return b,{"url":url,"http_status":r.status,"content_range":r.headers.get("Content-Range"),"bytes":len(b),"sha256":hashlib.sha256(b).hexdigest(),"retrieved":dt.datetime.now(dt.timezone.utc).isoformat()}
def directory(b,size,start):
    i=b.rfind(b"PK\x05\x06")
    if i<0 or i+22>len(b):raise ValueError("ZIP end directory absent")
    disk,cd_disk,on_disk,total,cd_size,cd_offset,comment=struct.unpack_from("<HHHHIIH",b,i+4)
    if disk or cd_disk or on_disk!=total or i+22+comment!=len(b):raise ValueError("unsupported ZIP layout")
    if total==65535 or cd_size==4294967295 or cd_offset==4294967295:raise ValueError("ZIP64 requires separate parser")
    p=cd_offset-start
    if p<0 or p+cd_size>i:raise ValueError("central directory not in bounded sample")
    entries=[]
    for _ in range(total):
        if b[p:p+4]!=b"PK\x01\x02" or p+46>len(b):raise ValueError("central directory signature")
        flags,method=struct.unpack_from("<HH",b,p+8)
        crc,compressed,uncompressed=struct.unpack_from("<III",b,p+16)
        n,e,c=struct.unpack_from("<HHH",b,p+28)
        off=struct.unpack_from("<I",b,p+42)[0]
        name=b[p+46:p+46+n].decode("utf-8" if flags&2048 else "cp437")
        if off>=size or p+46+n+e+c>i:raise ValueError("ZIP entry bounds")
        entries.append({"name":name,"compressed_bytes":compressed,"uncompressed_bytes":uncompressed,"method":method,"local_header_offset":off,"crc32":f"{crc:08x}","encrypted":bool(flags&1)})
        p+=46+n+e+c
    if p!=cd_offset-start+cd_size:raise ValueError("central directory size mismatch")
    return entries
def archive(task):
    fileid,size,year=ARCHIVES[task];start=size-65557
    b,m=get("https://api.figshare.com/v2/file/download/"+str(fileid),65557,f"bytes={start}-{size-1}")
    if m["content_range"]!=f"bytes {start}-{size-1}/{size}" or len(b)!=65557:raise ValueError("range mismatch")
    entries=directory(b,size,start)
    tiffs=[x for x in entries if re.search(r"\.tiff?$",x["name"],re.I)]
    return {"source":m,"archive_year":year,"archive_size":size,"directory_verified":True,"entries":entries,"tiff_count":len(tiffs),"compression_methods":sorted({x["method"] for x in tiffs}),"tiff_total_compressed":sum(x["compressed_bytes"] for x in tiffs),"partial_read_confirmed":True}
def mask():
    b,m=get("https://jrc-ghsl.s3.amazonaws.com/?list-type=2&prefix=ghs-built-s/r2023a/&delimiter=%2F&max-keys=100",1000000);root=ET.fromstring(b)
    return {"source":m,"prefixes":[x.text for x in root.findall(".//{*}CommonPrefixes/{*}Prefix")],"keys":[{"key":x.findtext("{*}Key"),"size":x.findtext("{*}Size")} for x in root.findall(".//{*}Contents")],"truncated":root.findtext("{*}IsTruncated")}
def flares():
    b,m=get("https://zenodo.org/records/23091822/files/data_dictionary.csv?download=1",250000)
    r=csv.reader(io.StringIO(b.decode("utf-8-sig")));rows=list(r)
    if len(rows)<2 or len(rows[0])<2 or any(len(x)!=len(rows[0]) for x in rows):raise ValueError("not dictionary")
    return {"source":m,"columns":rows[0],"rows":len(rows)-1,"coordinate_period_rows":[x for x in rows[1:] if re.search(r"latitude|longitude|coordinates|year|month|date|site_id", " ".join(x),re.I)][:40]}
def main():
    task=sys.argv[1];out=pathlib.Path("range-output")/task;out.mkdir(parents=True)
    try:r={"status":"parsed",**(archive(task) if task in ARCHIVES else {"mask":mask,"flares":flares}[task]())}
    except urllib.error.HTTPError as e:r={"status":"blocked","reason":"HTTP_"+str(e.code)}
    except Exception as e:r={"status":"blocked","reason":type(e).__name__+":"+str(e)[:200]}
    r.update(task=task,core_admissions=0)
    (out/"result.json").write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({k:v for k,v in r.items() if k!="entries"},ensure_ascii=False))
if __name__=="__main__":main()
