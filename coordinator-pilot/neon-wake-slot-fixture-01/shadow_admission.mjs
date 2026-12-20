// Contracts only: no HTTP transport, live DB, credential or model call.
import { inspectDelivery } from "./neon_slot_adapter.mjs";

const BLOCK = (reason) => ({state:reason, wouldClaim:false, sent:false});
const KEY = ["triggerId", "scheduledAt", "invocationId", "marker"];

export function makeShadowAdmission({boundary, scope, expected, readCapacity, claimShadow, maxAgeMs=120000, futureSkewMs=2000}) {
  if (typeof boundary !== "function" || typeof readCapacity !== "function" ||
      typeof claimShadow !== "function" || !Number.isInteger(maxAgeMs) || maxAgeMs < 0 ||
      !Number.isInteger(futureSkewMs) || futureSkewMs < 0) throw new TypeError("invalid trusted adapters");
  return async ({method, header, body, nowMs}) => {
    if (method !== "POST" || !Number.isSafeInteger(nowMs)) return BLOCK("invalid_request");
    try {
      const occurrence = inspectDelivery({
        hostBoundary: await boundary(), scope, expected, header, body
      });
      if (occurrence.kind !== "verified_occurrence") return BLOCK(occurrence.reason);
      const age=nowMs-Date.parse(occurrence.scheduledAt);
      if (age < -futureSkewMs || age > maxAgeMs) return BLOCK("outside_fresh_window");
      const key=Object.freeze(Object.fromEntries(KEY.map(k=>[k,occurrence[k]])));
      const c=await readCapacity(key);
      if (!c || c.state !== "allowed" || !Number.isSafeInteger(c.expiresMs) || c.expiresMs <= nowMs ||
          !Number.isSafeInteger(c.observedMs) || c.observedMs > nowMs ||
          nowMs-c.observedMs > 30000 || KEY.some(k=>c[k]!==key[k])) {
        return BLOCK(c?.state==="capped"?"capacity_capped":"capacity_unverified");
      }
      const result=await claimShadow(key,Object.freeze({asOf:nowMs,expiresMs:c.expiresMs}));
      if (!["claim_fixture_only","already_claimed","duplicate","unknown_hold","conflict"].includes(result)) {
        return BLOCK("claim_unverified");
      }
      return {state:result,wouldClaim:result==="claim_fixture_only",sent:false};
    } catch {
      return BLOCK("dependency_uncertain");
    }
  };
}
