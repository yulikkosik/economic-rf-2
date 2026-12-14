"""Bounded Tavily keyless pilot using official REST interface. No credentials or purchases."""
import datetime,json,hashlib,pathlib,urllib.request,urllib.error,urllib.parse,os
def main():
    q="Russia regional food retail price weekly observations independent retailer scanner data academic research"
    payload=json.dumps({"query":q,"search_depth":"basic","max_results":5,"include_answer":False,"include_raw_content":False}).encode()
    req=urllib.request.Request("https://api.tavily.com/search",data=payload,headers={"Content-Type":"application/json","X-Tavily-Access-Mode":"keyless"},method="POST")
    summary={"source":"https://tavily.com/agent-setup/SKILL.md","endpoint":"https://api.tavily.com/search","mode":"keyless","query":q,"retrieved":datetime.datetime.now(datetime.timezone.utc).isoformat(),"core_admissions":0,"authenticated_account_verified":False}
    try:
        with urllib.request.urlopen(req,timeout=45) as r:
            raw=r.read(1000001)
            if len(raw)>1000000:raise ValueError("response cap exceeded")
            body=json.loads(raw);items=body["results"]
            if not isinstance(items,list):raise ValueError("results not a list")
            results=[]
            for item in items[:5]:
                url=item.get("url","")
                if urllib.parse.urlsplit(url).scheme not in ("http","https"):continue
                results.append({"url":url,"title":str(item.get("title",""))[:300],"status":"source_candidate_not_audited"})
            summary.update(status="success",http_status=r.status,sha256=hashlib.sha256(raw).hexdigest(),results=results,result_count=len(results))
    except urllib.error.HTTPError as e:
        summary.update(status="blocked",http_status=e.code,result_count=0,error="HTTP "+str(e.code)+"; no retry or limit bypass")
    except Exception as e:
        summary.update(status="blocked",result_count=0,error=type(e).__name__)
    out=pathlib.Path("data/tavily_pilot/runs")/(os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"])
    out.mkdir(parents=True,exist_ok=True)
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(summary,ensure_ascii=False))
if __name__=="__main__":main()
