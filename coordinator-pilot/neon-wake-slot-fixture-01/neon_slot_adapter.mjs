// Offline candidate only. Neon-hosted headers are trusted only at the hosted
// function boundary. This module never publishes, retries, or grants capacity.
const UTC_10 = /^([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:([0-9]{2}):00)(?:\.000)?Z$/;
const INVOCATION = /^[A-Za-z0-9_-]{1,128}$/;
const TRIGGER = /^trigger-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

export function canonicalSlot(value) {
  if (typeof value !== "string") return null;
  const m = UTC_10.exec(value);
  if (!m || m[0] !== value || Number(m[2]) % 10 !== 0) return null;
  const iso = m[1] + ".000Z";
  const instant = new Date(iso);
  return !Number.isFinite(instant.valueOf()) || instant.toISOString() !== iso ? null : iso;
}

export function inspectDelivery({hostBoundary, header, body, scope, expected} = {}) {
  const hold = (reason) => ({kind:"hold", reason, launchAuthorized:false});
  if (hostBoundary !== "verified_neon_context" || !header) return hold("unverified_ingress");
  if (typeof header !== "string" || !INVOCATION.test(header) ||
      body?.version !== 1 || body?.invocation_id !== header ||
      body?.trigger?.type !== "schedule") return hold("invalid_envelope");
  const labelKeys = ["projectId","branchId","functionSlug","path"];
  if (!expected || !scope || labelKeys.some((k) => typeof expected[k] !== "string" ||
      expected[k].length === 0 || scope[k] !== expected[k]) ||
      typeof expected.triggerId !== "string" || !TRIGGER.test(expected.triggerId) ||
      body.trigger.id !== expected.triggerId ||
      typeof expected.triggerName !== "string" || expected.triggerName.length === 0 ||
      body.trigger.name !== expected.triggerName) return hold("wrong_scope");
  const scheduledAt = canonicalSlot(body?.data?.scheduled_at);
  if (!scheduledAt) return hold("invalid_slot");
  return {kind:"verified_occurrence", marker:"ENGIE-WAKE", triggerId:expected.triggerId,
    scheduledAt, invocationId:header, launchAuthorized:false};
}

export function readPriorEngie(text, metadata, expected) {
  if (typeof text !== "string" || text.length > 128 || !expected ||
      ![expected.repositoryId, expected.pr, expected.authorId].every((id) => Number.isSafeInteger(id) && id > 0) ||
      metadata?.repositoryId !== expected?.repositoryId || metadata?.pr !== expected?.pr ||
      metadata?.authorId !== expected?.authorId || metadata?.event !== "created" ||
      metadata?.topLevel !== true) return null;
  const m = /^ENGIE-WAKE NEON63 ([^\s]+)$/.exec(text);
  if (!m || m[0] !== text) return null;
  return canonicalSlot(m[1]);
}
