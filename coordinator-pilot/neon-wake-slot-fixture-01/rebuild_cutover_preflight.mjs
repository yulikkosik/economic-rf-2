// Offline-only, pure check. Inputs are untrusted unless independently verified.
// No Neon/GitHub connection, credentials, or authority to change a trigger.
const scope={"id":"trigger-deb6f8cb-fc0d-48a9-9109-c768f983655c","name":"engie-wake63-10m","cron":"0,10,20,30,40,50 * * * *","old":"engiewake63","oldDeployment":2};
export function inspectCutover(current, original, next, checks) {
  const hold = reason => ({state:"hold",reason,mutation:false});
  if (!current || current.trigger_id !== scope.id || current.name !== scope.name ||
      current.type !== "schedule" || current.function_slug !== scope.old ||
      current.schedule?.cron !== scope.cron || current.function_path !== "/" ||
      current.enabled !== true || current.inherited !== false || !Number.isSafeInteger(current.version))
    return hold("existing_schedule_does_not_match");
  if (original?.slug !== scope.old || original.active_deployment?.id !== scope.oldDeployment ||
      original.active_deployment?.status !== "completed")
    return hold("rollback_target_not_preserved");
  if (next?.slug !== "engiewake63rebuild" || !Number.isSafeInteger(next.active_deployment?.id) ||
      next.active_deployment?.status !== "completed")
    return hold("replacement_not_deployed");
  const id = next.active_deployment.id;
  if (!Array.isArray(next.active_deployment.secrets) ||
      next.active_deployment.secrets.length !== 1 || next.active_deployment.secrets[0] !== "GH_WAKE_TOKEN")
    return hold("replacement_secret_not_configured");
  if (checks?.deployment !== id || checks.verifiedIdentity !== true ||
      checks.hostedIngress !== true || checks.concurrentClaim !== true ||
      checks.noParallelTrigger !== true || checks.modelSpend === true || checks.onFreePlan !== true)
    return hold("verification_incomplete");
  return {state:"ready_for_review",mutation:false,existingTriggerVersion:current.version,expectedRollbackSlug:scope.old};
}
