"""Bounded discovery + evidence capture; no automatic core admissions."""
import datetime as dt, hashlib, json, os, pathlib, re, sys, urllib.request, urllib.error, urllib.parse
TASKS = {
 "prices": ("Russia retail actual consumer spending prices 2026 November Romir чек покупки индекс", ["romir.ru","kommersant.ru"], r"чек|цен|покуп|расход|spending|price|basket"),
 "agriculture": ("Россия урожай 2026 зерно урожайность цены аграрии ноябрь 2026 полевые данные", ["agroinvestor.ru","apk-inform.com","sovecon.ru"], r"урож|зерн|пшениц|тонн|hectare|harvest|grain"),
 "regional_budget": ("дефицит региональных бюджетов Россия 2026 ноябрь сокращение расходов собственные доходы независимый анализ", ["thebell.io","verstka.media","kommersant.ru","istories.media"], r"бюджет|дефицит|расход|доход|budget|deficit"),
 "corporate": ("Россия банкротства предприятий 2026 ноябрь долги поставщикам неплатежи свидетельства компаний", ["kommersant.ru","thebell.io","frankmedia.ru"], r"банкрот|долг|неплат|просроч|default|bankrupt"),
 "banking": ("Россия банки просрочка корпоративных кредитов 2026 ноябрь данные банков независимый анализ", ["frankmedia.ru","thebell.io","kommersant.ru"], r"кредит|просроч|ликвид|долг|loan|liquidity"),
 "industry": ("Россия промышленность 2026 ноябрь выпуск производство загрузка предприятия опрос PMI S&P Global", ["spglobal.com","kommersant.ru","thebell.io"], r"производ|выпуск|промышлен|pmi|output|manufactur"),
 "transport": ("Россия железнодорожные перевозки 2026 ноябрь погрузка контейнеры операторы перевозок данные", ["rzd-partner.ru","kommersant.ru","infraone.ru"], r"погруз|перевоз|контейнер|cargo|freight"),
 "trade": ("Russia bilateral imports exports 2026 October November independent mirror customs China India Japan trade statistics", ["jetro.go.jp","customs.go.jp","commerce.gov.in","kse.ua","reuters.com"], r"import|export|trade|импорт|экспорт|торгов")
}
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
class ApiError(Exception): pass

def request(endpoint,key,payload):
    req=urllib.request.Request(endpoint,data=json.dumps(payload).encode(),
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},method="POST")
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=65) as r:
            raw=r.read(3_000_001)
            if len(raw)>3_000_000: raise ApiError("response_too_large")
            obj=json.loads(raw)
    except urllib.error.HTTPError as e: raise ApiError("http_"+str(e.code)) from None
    except (OSError,ValueError): raise ApiError("network_or_json") from None
    if not isinstance(obj,dict): raise ApiError("invalid_object")
    return obj

def approved(url, domains):
    try:
        p=urllib.parse.urlsplit(url)
        return p.scheme=="https" and not p.username and not p.password and p.port in (None,443) and any(p.hostname==d or p.hostname.endswith("."+d) for d in domains)
    except (TypeError,ValueError,AttributeError): return False

def canonical(url):
    p=urllib.parse.urlsplit(url)
    return (p.hostname,p.path.rstrip("/"))

NUM=re.compile(r"\d[\d \u00a0]*(?:[.,]\d+)?\s*(?:%|млрд|млн|тыс\.?|руб\.?|тонн|кг|billion|million|percent|tonnes|roubles|rubles|points|пункт)",re.I)
def evidence(md,topic):
    # Store short, verbatim evidence windows, never whole articles. They are
    # candidate excerpts, not parsed economic observations.
    words=re.sub(r"\s+"," ",md.replace("**","")).split()
    out=[]
    for i,w in enumerate(words):
        if not re.search(r"\d",w): continue
        chunk=" ".join(words[max(0,i-8):i+14])
        if NUM.search(chunk) and re.search(topic,chunk,re.I) and chunk not in out:
            out.append(chunk)
            # At most one <=22-word quotation per source.
            break
    return out

def selftest():
    assert approved("https://www.romir.ru/path",["romir.ru"])
    assert not approved("https://romir.ru.evil.example/path",["romir.ru"])
    assert not approved("https://romir.ru@evil.example/path",["romir.ru"])
    assert evidence("По данным компании продажи выросли на 12% за месяц",r"продаж")
    assert not evidence("В 2026 году опубликовано сообщение",r"сообщ")
    assert not evidence("a"*100,r"")
    print("offline safeguards passed")

def main(task):
    query,domains,topic=TASKS[task]
    out=pathlib.Path("research-output")/task;out.mkdir(parents=True,exist_ok=False)
    report={"task":task,"query":query,"domains":domains,"retrieved_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"search_requests":0,"scrape_requests":0,"core_admitted":0,"status":"not_started","sources":[]}
    try:
        tk=os.environ.get("TAVILY_API_KEY");fk=os.environ.get("FIRECRAWL_API_KEY")
        if not tk or not fk: raise ApiError("missing_secret")
        report["search_requests"]=1
        result=request("https://api.tavily.com/search",tk,{"query":query,"search_depth":"basic","auto_parameters":False,"max_results":3,"include_domains":domains,"include_answer":False,"include_raw_content":False})
        candidates=[]
        for x in result.get("results",[]):
            if not isinstance(x,dict) or not approved(x.get("url"),domains): continue
            url=x["url"]
            if any(canonical(y["url"])==canonical(url) for y in candidates):continue
            candidates.append({"url":url,"title":str(x.get("title",""))[:300],"search_score":x.get("score"),"classification":"discovery_only"})
        report["sources"]=candidates
        if not candidates: raise ApiError("no_approved_sources")
        url=candidates[0]["url"];report["scrape_requests"]=1
        response=request("https://api.firecrawl.dev/v2/scrape",fk,{"url":url,"formats":["markdown"],"onlyMainContent":True})
        data=response.get("data") or {};meta=data.get("metadata") or {};md=data.get("markdown")
        if response.get("success") is not True or not isinstance(md,str) or len(md)<200 or meta.get("statusCode")!=200 or meta.get("error") or data.get("warning") or response.get("warning"):raise ApiError("source_invalid")
        if not approved(meta.get("sourceURL"),domains) or not approved(meta.get("url"),domains) or canonical(meta["sourceURL"])!=canonical(url) or canonical(meta["url"])!=canonical(url):raise ApiError("source_url_mismatch")
        matches=evidence(md,topic)
        report["evidence"]={"source_url":url,"markdown_sha256":hashlib.sha256(md.encode()).hexdigest(),"markdown_chars":len(md),"published_hint":str(meta.get("publishedTime") or meta.get("article:published_time") or "")[:100],"excerpt":matches[0] if matches else None,"classification":"unverified_numeric_context_candidate","core_admitted":False,"limitations":"Date, measurement period, unit, origin, definition and independence require review. Not a verified economic observation."}
        report["status"]="numeric_context_candidate" if matches else "source_read_no_numeric_match"
    except ApiError as e:
        report["status"]="blocked";report["reason"]=str(e)
    finally:
        (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("Task",task,"status",report["status"],"search",report["search_requests"],"scrape",report["scrape_requests"])

if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]:selftest()
    else: main(sys.argv[1])
