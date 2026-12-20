// Inert Neon-compatible Fetch handler factory. No transport, DB or scheduling.
export const ROUTE = "/dot-wake-dry-run";
const TRIGGER = /^trigger-[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/;
const UTC_MINUTE = /^\d{4}-\d\d-\d\dT\d\d:\d\d:00(?:\.000)?Z$/;

export function occurrenceKey(triggerId, scheduledAt) {
  if (typeof triggerId !== "string" || !TRIGGER.test(triggerId)
      || typeof scheduledAt !== "string" || !UTC_MINUTE.test(scheduledAt)) return null;
  const date = new Date(scheduledAt);
  if (!Number.isFinite(date.valueOf())) return null;
  const canonical = date.toISOString();
  if (canonical !== scheduledAt.replace(/:00Z$/, ":00.000Z")) return null;
  return triggerId + ":" + canonical; // Deliberately not shared in an HTTP response.
}

function result(status, disposition) {
  return Response.json({ disposition, sent: false, launch_authorized: false },
    { status, headers: { "cache-control": "no-store" } });
}

export function makeDryRunHandler({ parseTriggerDelivery, environment } = {}) {
  const triggerId = environment?.expectedTriggerId;
  const enabled = environment?.mode === "review_only" && typeof triggerId === "string"
    && TRIGGER.test(triggerId) && typeof parseTriggerDelivery === "function";

  return async function handle(request) {
    if (!(request instanceof Request)) return result(400, "invalid_request");
    const url = new URL(request.url);
    if (url.pathname !== ROUTE || url.search || url.hash) return result(404, "wrong_route");
    if (request.method !== "POST") return result(405, "wrong_method");
    if (!enabled) return result(403, "closed_unconfigured");

    // Inject the official parser in a separately reviewed Neon runtime pairing.
    // Verified syntax alone does not authenticate a public caller outside Neon's proxy.
    let parsed;
    try {
      parsed = await parseTriggerDelivery(request);
    } catch {
      return result(401, "unverified_delivery");
    }
    if (parsed?.ok !== true) {
      return parsed?.error === "invalid_body"
        ? result(400, "invalid_delivery") : result(401, "unverified_delivery");
    }
    const invocation = parsed.invocation;
    if (invocation?.type !== "schedule" || invocation.trigger?.type !== "schedule") {
      return result(400, "wrong_trigger_type");
    }
    if (invocation.trigger.id !== triggerId) return result(403, "wrong_trigger");
    if (!occurrenceKey(triggerId, invocation.data?.scheduledAt)) return result(400, "invalid_slot");
    return result(200, "verified_schedule_dry_run_only");
  };
}
