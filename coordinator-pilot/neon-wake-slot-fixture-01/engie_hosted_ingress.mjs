// Verified deployment must call this only at the Neon Functions hosted proxy.
// Supply the official parseTriggerDelivery from @neon/functions/triggers.
// Local callers and non-Neon proxies are not authenticated by this module.
export function makeEngieHostedIngress({parseTriggerDelivery,clock=Date.now}={}) {
  if (typeof parseTriggerDelivery!=="function" || typeof clock!=="function") throw new TypeError("invalid hosted parser");
  return async input=>{
    const deny={kind:"hold",allowed:false};
    try {
      if (input?.method!=="POST" || typeof input.url!=="string" ||
          /^https:\/\/[a-z0-9.-]+\/$/.exec(input.url)?.[0]!==input.url ||
          !input.headers?.get("x-neon-trigger-invocation-id")) return deny;
      const result=await parseTriggerDelivery(input);
      const v=result?.invocation;
      if (result?.ok!==true || v?.type!=="schedule" ||
          v?.trigger?.id!=="trigger-deb6f8cb-fc0d-48a9-9109-c768f983655c" ||
          v?.trigger?.name!=="engie-wake63-10m") return deny;
      const raw=v.data?.scheduledAt;
      if(typeof raw!=="string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:[0-5]0:00(?:\.000)?Z$/.test(raw)
         || ![20,24].includes(raw.length)) return deny;
      const iso=raw.endsWith(".000Z")?raw:raw.slice(0,-1)+".000Z";
      const date=new Date(iso);
      if(!Number.isFinite(date.valueOf())||date.toISOString()!==iso) return deny;
      const age=clock()-date.valueOf();
      if(!Number.isFinite(age)||age< -2000||age>120000) return deny;
      return {kind:"verified_occurrence",allowed:true,triggerId:v.trigger.id,scheduledAt:iso};
    } catch {return deny;}
  };
}
