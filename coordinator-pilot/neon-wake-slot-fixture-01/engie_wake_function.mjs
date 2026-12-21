// Composition boundary only. This is not an enabled endpoint.
// Inject hosted Neon verification, persistent claim and receipt storage, and scoped GitHub transport.
import { deliverEngieWake } from "./engie_wake_sender.mjs";
export function makeWakeFunction({verifyOccurrence, atomicClaim, recordResult, postComment, makeResponse, log=null}) {
  if ([verifyOccurrence,atomicClaim,recordResult,postComment,makeResponse].some(x=>typeof x!=="function") ||
      (log!==null&&typeof log!=="function")) throw new Error("wake_adapters_missing");
  return {async fetch(request){
    if(request?.method!=="POST") return makeResponse({state:"method_not_allowed"},405);
    let result;
    try {
      result=await deliverEngieWake(request,{verifyOccurrence,atomicClaim,postComment,recordResult});
    } catch {result={state:"held",reason:"unconfirmed"};}
    const decision=result?.confirmed===true && result.state==="published" ? "published" :
      ({invalid_occurrence:"rejected",not_claimed:"held_duplicate",admission_unknown:"held_admission",
        publication_unconfirmed:"held_publication",result_not_persisted:"held_receipt"})[result?.reason]??"held";
    // Logging failure after a side effect must not turn into a scheduled retry.
    if(log)try{log({kind:"engie_wake",decision});}catch{}
    // A processed delivery always returns a deterministic result; no redelivery on uncertainty.
    return makeResponse({state:decision},decision==="rejected"?401:200);
  }};
}
