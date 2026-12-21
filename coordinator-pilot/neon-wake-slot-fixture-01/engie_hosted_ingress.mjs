// Call only at the hosted Neon Functions proxy. The official parser binds the
// proxy-supplied invocation header to the delivery body. Request.url is used
// only for routing; the runtime may represent the proxy hop differently.
export function makeEngieHostedIngress({parseTriggerDelivery,clock=Date.now,onReject=()=>{}}={}) {
  if ([parseTriggerDelivery,clock,onReject].some(x=>typeof x!=="function")) throw new TypeError("invalid hosted parser");
  return async input=>{
    const reject=reason=>{
      try { onReject(reason); } catch {}
      return {kind:"hold",allowed:false};
    };
    try {
      if (input?.method!=="POST" || typeof input.url!=="string") return reject("wrong_route");
      const url=new URL(input.url);
      if (!["https:","http:"].includes(url.protocol) || url.pathname!=="/" || url.search || url.hash ||
          url.username || url.password) return reject("wrong_route");
      // Parse explicitly with the SDK's portable overload so Request objects from
      // another runtime realm do not fail the SDK's instanceof check.
      if (!input.headers?.get("x-neon-trigger-invocation-id")) return reject("missing_header");
      let body;
      try { body=await input.json(); } catch { return reject("invalid_body"); }
      const result=await parseTriggerDelivery({headers:input.headers,body});
      if (result?.ok!==true) {
        const reason=result?.error;
        return reject(["missing_header","invalid_body","invocation_id_mismatch"].includes(reason)?reason:"parser_rejected");
      }
      const v=result.invocation;
      if (v?.type!=="schedule" || v.trigger?.id!=="trigger-deb6f8cb-fc0d-48a9-9109-c768f983655c" ||
          v.trigger?.name!=="engie-wake63-10m") return reject("wrong_trigger");
      const raw=v.data?.scheduledAt;
      if(typeof raw!=="string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:[0-5]0:00(?:\.000)?Z$/.test(raw) ||
         ![20,24].includes(raw.length)) return reject("invalid_slot");
      const iso=raw.endsWith(".000Z")?raw:raw.slice(0,-1)+".000Z";
      const date=new Date(iso);
      if(!Number.isFinite(date.valueOf())||date.toISOString()!==iso) return reject("invalid_slot");
      const age=clock()-date.valueOf();
      if(!Number.isFinite(age)||age< -2000||age>120000) return reject("outside_window");
      return {kind:"verified_occurrence",allowed:true,triggerId:v.trigger.id,scheduledAt:iso};
    } catch {return reject("invalid_request");}
  };
}
