// Adapter for Neon-owned adaptive planning. authenticate is the native Neon
// signed-trigger parser wrapped with exact branch, trigger and route matching.
// claimDue is the restricted SQL adapter; publish is the existing fixed PR 63 sender.
// A previously committed database claim never becomes retryable after a failure.
const SLOT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00\.000Z$/;
const valid = s => typeof s === "string" && SLOT.test(s) &&
 Number.isFinite(Date.parse(s)) && new Date(s).toISOString() === s;
export function ownedEtaHandler({ expectedTrigger, authenticate, claimDue, publish, now = Date.now }) {
 if (!/^trigger-[a-f0-9-]{36}$/.test(expectedTrigger) ||
     [authenticate, claimDue, publish, now].some(x => typeof x !== "function"))
   throw new TypeError("invalid_eta_dependencies");
 return async request => {
   let tick;
   try {tick = await authenticate(request);} catch {return "invalid_trigger";}
   if (tick?.triggerId !== expectedTrigger || !valid(tick?.scheduledAt)) return "invalid_trigger";
   const slot = tick.scheduledAt;
   const observed = now();
   if (!Number.isFinite(observed) || observed < Date.parse(slot) ||
       observed - Date.parse(slot) > 90_000) return "invalid_tick";
   let rows;
   try { rows = await claimDue(slot); } catch { return "claim_unknown_do_not_retry"; }
   if (!Array.isArray(rows) || rows.length !== 1) return "bad_claim_receipt";
   const r = rows[0];
   if (r?.decision !== "claimed")
     return ["waiting","already_claimed","quota_hold","no_plan","missed_no_replay","invalid_tick"].includes(r?.decision)
       ? r.decision : "bad_claim_receipt";
   const due = r.next_at instanceof Date && Number.isFinite(r.next_at.valueOf())
     ? r.next_at.toISOString() : r.next_at;
   if (due !== slot || typeof r.owner_event !== "string" ||
       !/^[A-Za-z0-9_:-]{1,180}$/.test(r.owner_event)) return "bad_claim_receipt";
   // No automatic resend. publish must independently hold a route+slot key.
   // This result only confirms publication, not an actual Doti wake.
   try {
     return (await publish({triggerId:expectedTrigger,scheduledAt:slot,lane:"adaptive"})) === "published"
       ? "published" : "publication_unknown_do_not_retry";
   } catch {return "publication_unknown_do_not_retry";}
 };
}
