// Review candidate. This decides only whether a complete, trusted history
// already proves a scheduled occurrence. It never sends or authorizes a send.
import {canonicalSlot, readPriorEngie} from "./neon_slot_adapter.mjs";

export function inspectWakeHistory({scheduledAt, scope, observations, coverage, trustedScope} = {}) {
  const hold = reason => ({state:"hold",reason,publishAuthorized:false});
  const slot=canonicalSlot(scheduledAt);
  const scopeKeys=["repositoryId","pr","authorId"];
  if (!slot || !scope || !trustedScope || scopeKeys.some(k =>
    !Number.isSafeInteger(trustedScope[k]) || trustedScope[k] < 1 ||
    trustedScope[k] !== scope[k])) return hold("wrong_scope_or_slot");
  if (!Array.isArray(observations) || observations.length > 500 ||
      observations.some(r=>!r || typeof r.body !== "string" || !r.metadata)) {
    return hold("history_unavailable");
  }
  if (observations.some(r=>readPriorEngie(r.body,r.metadata,trustedScope)===slot)) {
    return {state:"duplicate",reason:"same_exact_occurrence",publishAuthorized:false};
  }
  if (!coverage || coverage.completeForOccurrence !== true ||
      canonicalSlot(coverage.occurrence) !== slot ||
      coverage.repositoryId !== trustedScope.repositoryId || coverage.pr !== trustedScope.pr) {
    return hold("history_incomplete");
  }
  return {state:"not_seen",reason:"no_exact_occurrence_in_complete_history",publishAuthorized:false};
}
