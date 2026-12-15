"""Verify exact monthly TIFF extraction from publicly range-readable ZIP archives."""
import datetime as dt,hashlib,json,pathlib,re,struct,sys,tempfile,urllib.request,urllib.error,xml.etree.ElementTree as ET,zlib,math
SPECS={"1992-04":dict(fileid=61878016,size=1680231352,off=35,compressed=181953856,uncompressed=213998627,crc="d94db604",name="1992/SVDNB_npp_simulated_199204.tif"),"2022-01":dict(fileid=61858450,size=2072597804,off=35,compressed=171881398,uncompressed=188825629,crc="1340b41e",name="2022/SVDNB_npp_202201.tif")}
def range_extract(task):
    import rasterio
    from rasterio.windows import Window
    s=SPECS[task];start=s["off"];end=start+s["compressed"]+4095
    url="https://api.figshare.com/v2/file/download/"+str(s["fileid"])
    req=urllib.request.Request(url,headers={"Range":f"bytes={start}-{end}","Accept-Encoding":"identity","User-Agent":"EconomicRFResearch/1.0"})
    with tempfile.TemporaryDirectory() as tmp:
        dest=pathlib.Path(tmp)/"monthly.tif"
        with urllib.request.urlopen(req,timeout=60) as r:
            if r.status!=206 or r.headers.get("Content-Range")!=f"bytes {start}-{end}/{s['size']}":raise ValueError("range mismatch; body not read")
            h=r.read(30)
            if len(h)!=30 or h[:4]!=b"PK\x03\x04":raise ValueError("local header")
            flags,method=struct.unpack_from("<HH",h,6)
            n,e=struct.unpack_from("<HH",h,26)
            if flags&1 or method!=8 or n+e+30>4096:raise ValueError("unsupported local header")
            name=r.read(n).decode("utf-8" if flags&2048 else "cp437")
            if name!=s["name"] or len(r.read(e))!=e:raise ValueError("entry identity")
            rem=s["compressed"];d=zlib.decompressobj(-15);crc=0;sha=hashlib.sha256();nbytes=0
            with dest.open("wb") as f:
                while rem:
                    b=r.read(min(1024*1024,rem))
                    if not b:raise ValueError("truncated compressed data")
                    rem-=len(b);out=d.decompress(b)
                    nbytes+=len(out)
                    if nbytes>s["uncompressed"]:raise ValueError("expanded size cap")
                    crc=zlib.crc32(out,crc);sha.update(out);f.write(out)
                out=d.flush();nbytes+=len(out);crc=zlib.crc32(out,crc);sha.update(out);f.write(out)
            if not d.eof or d.unused_data or nbytes!=s["uncompressed"] or f"{crc:08x}"!=s["crc"]:raise ValueError("size or CRC mismatch")
        with rasterio.open(dest) as ds:
            w=min(64,ds.width);h=min(64,ds.height)
            # Metadata/decoding check only; arbitrary global central window is not a national estimate.
            arr=ds.read(1,window=Window(max(0,(ds.width-w)//2),max(0,(ds.height-h)//2),w,h),masked=True)
            import numpy as np
            valid=int(np.isfinite(arr.compressed()).sum())
            return {"source":url,"month":task,"compressed_bytes":s["compressed"],"decoded_bytes":nbytes,"crc32":f"{crc:08x}","sha256":sha.hexdigest(),"driver":ds.driver,"width":ds.width,"height":ds.height,"crs":str(ds.crs),"transform":list(ds.transform),"bounds":list(ds.bounds),"dtype":ds.dtypes[0],"nodata":str(ds.nodata),"units":list(ds.units),"tags":{str(k):str(v)[:500] for k,v in ds.tags().items()},"band_tags":{str(k):str(v)[:500] for k,v in ds.tags(1).items()},"sample_window_valid":valid,"source_type":"reconstructed" if task=="1992-04" else "VIIRS-era","scope":"raster integrity only; no national statistic"}
def mask():
    url="https://jrc-ghsl.s3.amazonaws.com/?list-type=2&prefix=ghs-built-s/r2023a/4326/&delimiter=%2F&max-keys=100"
    with urllib.request.urlopen(url,timeout=30) as r:b=r.read(1000001)
    if len(b)>1000000:raise ValueError("size cap")
    root=ET.fromstring(b)
    return {"source":url,"sha256":hashlib.sha256(b).hexdigest(),"prefixes":[x.text for x in root.findall(".//{*}CommonPrefixes/{*}Prefix")],"keys":[{"key":x.findtext("{*}Key"),"size":x.findtext("{*}Size")} for x in root.findall(".//{*}Contents")],"truncated":root.findtext("{*}IsTruncated")}
def criteria():
    # Pure numerical fixtures validate a weighted-mean kernel, not actual satellite data.
    def mean(vals,weights,valid):
        a=[(v,w) for v,w,ok in zip(vals,weights,valid) if ok and math.isfinite(v) and math.isfinite(w) and w>0]
        if not a:raise ValueError("no valid support")
        return sum(v*w for v,w in a)/sum(w for v,w in a)
    assert mean([1,3],[1,3],[True,True])==2.5
    assert mean([1,100],[1,1],[True,False])==1
    assert mean([0,2],[1,1],[True,True])==1
    assert mean([float("nan"),2],[1,1],[True,True])==2
    try:mean([3],[1],[False]);raise AssertionError("empty support")
    except ValueError:pass
    return {"fixture_tests":5,"criteria":["Fixed reference built-up area fractions; not total land area","Area-weighted mean on geographic grid; pixel area from latitude bounds","Internationally recognized RF geography; explicit boundary and mask versions","Exclude documented flares, fires and invalid observations; quantify valid coverage","Distinguish simulated and observed vintages; no assumed equivalence","Complete three months for quarter mean; no interpolation"],"scope":"synthetic kernel tests, no actual economic data"}
def main():
    t=sys.argv[1];p=pathlib.Path("extract-output")/t;p.mkdir(parents=True)
    try:r={"status":"parsed",**(range_extract(t) if t in SPECS else {"mask":mask,"criteria":criteria}[t]())}
    except urllib.error.HTTPError as e:r={"status":"blocked","reason":"HTTP_"+str(e.code)}
    except Exception as e:r={"status":"blocked","reason":type(e).__name__+":"+str(e)[:300]}
    r.update(task=t,core_admissions=0)
    (p/"result.json").write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n");print(json.dumps(r,ensure_ascii=False))
if __name__=="__main__":main()
