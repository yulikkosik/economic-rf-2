// Temporary, read-only live check for the rebuilt function. No database, no GitHub writes.
const cfg={"id":"trigger-74d61f26-3c2a-4a49-8f8b-1ef7885e6122","name":"engie-rebuild-key-probe-1457","slot":"2026-12-21T14:57:00.000Z","author":368142780,"repo":1493642304};
let used=false;
function out(state,status=200) { return Response.json({state},{status,headers:{"cache-control":"no-store"}}); }
async function getGitHub(path, token) {
  const response=await fetch("https://api.github.com"+path,{
    method:"GET", redirect:"error", signal:AbortSignal.timeout(4500),
    headers:{Authorization:"Bearer "+token,Accept:"application/vnd.github+json","X-GitHub-Api-Version":"2026-03-10"}
  });
  if(response.status!==200){try{await response.body?.cancel();}catch{};return {status:response.status};}
  return {status:200,document:await response.json()};
}
export default {async fetch(req) {
  if(req.method==="GET"&&new URL(req.url).pathname==="/")return out("staged");
  if(req.method!=="POST"||new URL(req.url).pathname!=="/key-proof")return out("not_found",404);
  const id=req.headers.get("x-neon-trigger-invocation-id");
  const now=Date.now(), slot=Date.parse(cfg.slot);
  if(!id || now<slot-5000 || now>slot+90000)return out("not_authorized",401);
  let event;
  try{event=await req.json();}catch{return out("invalid_event",400);}
  if(event?.version!==1 || event.invocation_id!==id || event.trigger?.type!=="schedule" ||
     event.trigger.id!==cfg.id || event.trigger.name!==cfg.name ||
     ![cfg.slot,cfg.slot.replace(".000Z","Z")].includes(event.data?.scheduled_at)) return out("not_authorized",401);
  if(used)return out("read_check_already_processed");
  used=true;
  try {
    const token=process.env.GH_WAKE_TOKEN;
    if(!/^github_pat_[A-Za-z0-9_]{30,250}$/.test(token??"")){console.log("ENGIE_KEY_PROBE no_secret");return out("no_secret");}
    const user=await getGitHub("/user",token);
    if(user.status!==200||user.document?.id!==cfg.author){
      console.log("ENGIE_KEY_PROBE identity_unverified",user.status);
      return out("identity_unverified");
    }
    const pull=await getGitHub("/repos/yulikkosik/economic-rf-2/pulls/63",token);
    const ok=pull.status===200&&pull.document?.number===63&&pull.document?.base?.repo?.id===cfg.repo;
    const state=ok?"read_ok":"pull_unverified";
    console.log("ENGIE_KEY_PROBE "+state,pull.status);
    return out(state);
  } catch {console.log("ENGIE_KEY_PROBE network_or_response_error");return out("unconfirmed");}
}};
