// Rebuild candidate with dependency injection only; not a deployed entrypoint.
// Production requires independently authenticated Neon input and a persistent atomicClaim.
// No credentials, network calls, public trigger, or updates to the database in this module.
const routing=Object.freeze({"repository":"yulikkosik/economic-rf-2","repositoryId":1493642304,"pr":63,"authorId":368142780});
export async function deliverEngieWake(event, adapters) {
  const hold = reason => ({state:"held",reason,confirmed:false});
  if (typeof adapters?.verifyOccurrence !== "function" ||
      typeof adapters?.atomicClaim !== "function" ||
      typeof adapters?.postComment !== "function" ||
      typeof adapters?.recordResult !== "function") return hold("missing_dependency");
  let slot, key, body;
  try {
    const verified=await adapters.verifyOccurrence(event);
    if (verified?.allowed !== true || verified.kind !== "verified_occurrence" ||
        verified.triggerId !== "trigger-deb6f8cb-fc0d-48a9-9109-c768f983655c" ||
        typeof verified.scheduledAt !== "string" ||
        !/^\d{4}-\d{2}-\d{2}T\d{2}:[0-5]0:00\.000Z$/.test(verified.scheduledAt)) return hold("invalid_occurrence");
    const d=new Date(verified.scheduledAt);
    if (!Number.isFinite(d.valueOf()) || d.toISOString() !== verified.scheduledAt) return hold("invalid_occurrence");
    slot=verified.scheduledAt;
    key=verified.triggerId+"/"+slot;
    body=`ENGIE-WAKE NEON63 ${slot}`;
    const claim=await adapters.atomicClaim(key);
    if (claim?.state !== "won" || claim.key !== key) return hold("not_claimed");
  } catch {
    return hold("admission_unknown");
  }
  let receipt;
  try {
    const response=await adapters.postComment({repository:routing.repository,pr:routing.pr,body});
    const id=response?.id;
    if (response?.status === 201 && Number.isSafeInteger(id) && id > 0 &&
        response.authorId === routing.authorId && response.body === body &&
        response.url === `https://github.com/${routing.repository}/pull/${routing.pr}#issuecomment-${id}`)
      receipt={state:"published",commentId:id,confirmed:true};
    else receipt=hold("publication_unconfirmed");
  } catch {
    receipt=hold("publication_unconfirmed");
  }
  try {
    if (await adapters.recordResult(key,receipt) !== true)
      return hold("result_not_persisted");
  } catch {return hold("result_not_persisted");}
  return receipt;
}
