"""Bounded inventory and raster-header pilot; no canonical observations."""
import sys,os,json,hashlib,re,struct,urllib.request,urllib.error,urllib.parse,datetime,pathlib,xml.etree.ElementTree as ET
BASE="https://huggingface.co/datasets/faviolc/hku-viirs-nighttime-lights-global"
TREE="https://huggingface.co/api/datasets/faviolc/hku-viirs-nighttime-lights-global/tree/main/1992_2024_monthly_ocean_filtered?recursive=true&limit=1000"
def get(url,cap=8_000_000,range_=None):
    h={"User-Agent":"EconomicRFResearch/1.0"}
    if range_:h["Range"]=range_
    with urllib.request.urlopen(urllib.request.Request(url,headers=h),timeout=45) as r:
        if range_:b=r.read(cap)
        else:
            b=r.read(cap+1)
            if len(b)>cap:raise ValueError("response size cap")
        return b,{"url":url,"status":r.status,"content_range":r.headers.get("Content-Range"),"bytes_read":len(b),"sha256":hashlib.sha256(b).hexdigest(),"retrieved_utc":datetime.datetime.now(datetime.timezone.utc).isoformat()}
def inventory():
    b,m=get("https://api.figshare.com/v2/articles/31321315/versions/2")
    j=json.loads(b);files=[{"name":x["name"],"size":x["size"],"md5":x.get("computed_md5"),"id":x["id"]} for x in j["files"]]
    return {"source":m,"doi":j.get("doi"),"license":j.get("license"),"files":files,"total_bytes":sum(x["size"] for x in files),"count":len(files)}
def tiff_header(b):
    order={b"II":"<",b"MM":">"}.get(b[:2])
    if not order:raise ValueError("not TIFF")
    fmt=struct.unpack_from(order+"H",b,2)[0]
    if fmt!=42:return {"format":fmt,"classic_ifd_parsed":False}
    offset=struct.unpack_from(order+"I",b,4)[0]
    if offset+2>len(b):return {"format":fmt,"first_ifd_offset":offset,"within_sample":False}
    count=struct.unpack_from(order+"H",b,offset)[0]
    tags={}
    for i in range(count):
        p=offset+2+i*12
        if p+12>len(b):break
        tag,typ,n=struct.unpack_from(order+"HHI",b,p)
        if tag in (256,257,258,259,277,278,322,323,324,325,339,33550,33922,42113):
            size={1:1,2:1,3:2,4:4,5:8,12:8}.get(typ,0)
            v={"type":typ,"count":n}
            if n==1 and typ in (3,4):v["value"]=struct.unpack_from(order+("H" if typ==3 else "I"),b,p+8)[0]
            elif size*n>4:v["offset"]=struct.unpack_from(order+"I",b,p+8)[0]
            tags[str(tag)]=v
    return {"format":fmt,"first_ifd_offset":offset,"tags":tags,"tiled":all(str(x) in tags for x in (322,323,324,325))}
def mirror():
    b,m=get(TREE);j=json.loads(b)
    files=[{"path":x["path"],"size":x.get("size"),"oid":x.get("oid"),"lfs_sha256":(x.get("lfs") or {}).get("oid")} for x in j if x.get("type")=="file" and re.search(r"\.tiff?$",x["path"],re.I)]
    if not files:raise ValueError("no TIFF files in tree")
    candidates=[x for x in files if re.search(r"2022",x["path"])]
    if not candidates:raise ValueError("no 2022 file; no arbitrary substitution")
    chosen=sorted(candidates,key=lambda x:x["path"])[0]
    url=BASE+"/resolve/main/"+urllib.parse.quote(chosen["path"],safe="/")
    raw,r=get(url,65536,"bytes=0-65535")
    return {"tree":m,"file_count_visible":len(files),"files":files,"visible_bytes":sum(x["size"] or 0 for x in files),"sample":chosen,"range":r,"header":tiff_header(raw),"partial_read_confirmed":r["status"]==206 and bool(r["content_range"])}
def mask():
    b,m=get("https://jrc-ghsl.s3.amazonaws.com/?list-type=2&prefix=ghs-built-s/&delimiter=%2F&max-keys=100")
    root=ET.fromstring(b);return {"source":m,"prefixes":[x.text for x in root.findall(".//{*}CommonPrefixes/{*}Prefix")],"keys":[{"key":x.findtext("{*}Key"),"size":x.findtext("{*}Size")} for x in root.findall(".//{*}Contents")],"truncated":root.findtext("{*}IsTruncated")}
def flares():
    b,m=get("https://zenodo.org/api/records/23091822");j=json.loads(b)
    return {"source":m,"title":j["metadata"]["title"],"doi":j.get("doi"),"license":j["metadata"].get("license"),"files":[{"name":x["key"],"size":x["size"],"checksum":x.get("checksum")} for x in j.get("files",[])]}
def main():
    t=sys.argv[1];out=pathlib.Path("nightlight-output")/t;out.mkdir(parents=True)
    try:r={"status":"parsed",**{"hku":inventory,"mirror":mirror,"built":mask,"flares":flares}[t]()}
    except urllib.error.HTTPError as e:r={"status":"blocked","reason":"HTTP_"+str(e.code)}
    except Exception as e:r={"status":"blocked","reason":type(e).__name__+":"+str(e)[:250]}
    r.update(task=t,core_admissions=0)
    (out/"result.json").write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({k:v for k,v in r.items() if k!="files"},ensure_ascii=False))
if __name__=="__main__":main()
