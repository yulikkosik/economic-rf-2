"""One bounded test of documented public CELLAR interface; archive evidence only."""
import hashlib,json,pathlib,re,subprocess,urllib.request,urllib.error,urllib.parse,sys
from datetime import datetime,timezone
out=pathlib.Path("cellar-output");out.mkdir(exist_ok=True)
celex="02014R0269-20211213"
url="https://publications.europa.eu/resource/celex/"+celex
r={"celex":celex,"source_url":url,"status":"blocked","core_admissions":0,"redirects":[],"requests_limit":3,"observed_utc":datetime.now(timezone.utc).isoformat(),"documentation":"https://op.europa.eu/en/web/cellar/cellar-data/publications"}
# Allow only named official hosts, HTTPS and at most two redirects. No credentials.
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urllib.parse.urlsplit(newurl)
        r["redirects"].append({"host":u.hostname,"scheme":u.scheme,"status":code})
        if len(r["redirects"])>2 or u.scheme!="https" or u.hostname not in ("publications.europa.eu","op.europa.eu","eur-lex.europa.eu") or u.port not in (443,None) or u.username or u.password:
            raise ValueError("unapproved redirect; stop")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
try:
    req=urllib.request.Request(url,headers={"Accept":"application/pdf","Accept-Language":"eng","Accept-Max-Cs-Size":"15000000","User-Agent":"EconomicRFResearch/1.0"})
    with urllib.request.build_opener(Redirect()).open(req,timeout=30) as resp:
        raw=resp.read(15000001);r["final_url"]=resp.geturl();r["content_type"]=resp.headers.get("Content-Type")
    if not raw.startswith(b"%PDF-") or len(raw)>15000000:raise ValueError("not bounded PDF; no repeat")
    p=out/"source.pdf";p.write_bytes(raw)
    txt=subprocess.check_output(["pdftotext","-layout",str(p),"-"],timeout=35)
    if len(txt)<400 or b"13.12.2021" not in txt[:12000] or b"269" not in txt[:12000]:raise ValueError("edition not established")
    (out/"source.txt").write_bytes(txt)
    r.update(status="retrieved_review_required",pdf_sha256=hashlib.sha256(raw).hexdigest(),text_sha256=hashlib.sha256(txt).hexdigest(),bytes=len(raw),candidate_amendments=sorted(set(re.findall(r"2021/\d+",txt[:16000].decode("utf-8","replace")))))
except urllib.error.HTTPError as e:r.update(reason="HTTP "+str(e.code)+"; stop without retry")
except (OSError,ValueError,subprocess.SubprocessError) as e:r.update(reason=str(e)[:300])
finally:
    (out/"result.json").write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(r,ensure_ascii=False))
