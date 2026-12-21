// Dry-run integration for the corrected exact-slot filter. No transport or live store.
import {inspectDelivery} from "./neon_slot_adapter.mjs";
import {inspectWakeHistory} from "./wake_history_filter_candidate.mjs";

export function makeWakeRepairShadow({expectedTrigger,trustedRepoScope,verifyBoundary,readHistory,previewClaim}) {
  if (![verifyBoundary,readHistory,previewClaim].every(f=>typeof f==="function")) throw new TypeError("missing shadow adapters");
  const stop = state => ({state,sent:false,publishAuthorized:false});
  return async function handle({method,header,body,scope,nowMs} = {}) {
    if (method!=="POST" || !Number.isSafeInteger(nowMs)) return stop("invalid_request");
    try {
      const delivery=inspectDelivery({hostBoundary:await verifyBoundary(),header,body,scope,expected:expectedTrigger});
      if (delivery.kind!=="verified_occurrence") return stop(delivery.reason);
      const age=nowMs-Date.parse(delivery.scheduledAt);
      if (age<0 || age>120000) return stop("outside_shadow_window");
      const key=Object.freeze({triggerId:delivery.triggerId,scheduledAt:delivery.scheduledAt,invocationId:delivery.invocationId});
      const past=await readHistory(key);
      const h=inspectWakeHistory({scheduledAt:key.scheduledAt,scope:past?.scope,
        coverage:past?.coverage,observations:past?.observations,trustedScope:trustedRepoScope});
      if (h.state!=="not_seen") return stop(h.reason);
      const decision=await previewClaim(key);
      return stop(decision==="claim_fixture_only"?"would_claim_in_shadow":"claim_not_verified");
    } catch {
      return stop("dependency_uncertain");
    }
  };
}
