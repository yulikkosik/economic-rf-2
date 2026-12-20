// Offline verification of curated GitHub approval metadata, not GitHub API authentication.
const roles = ['writer', 'verifier'];
const expectedFields = ['environment_id','run_id','attempt','initiator_id','reviewer_id'];
const eventFields = [...expectedFields,'role','environment_name','review_id','decision','bypassed','prevent_self_review','admin_bypass_allowed'];
const exact = (o, names) => !!o && Object.getPrototypeOf(o) === Object.prototype
  && Object.keys(o).length === names.length && names.every(k => Object.hasOwn(o,k));
const id = n => Number.isSafeInteger(n) && n > 0;
function verifyApprovalPair(expected, evidence) {
  const deny = {accepted:false,runtime_verified:false};
  if (!exact(expected,roles)||!exact(evidence,roles)) return deny;
  for (const role of roles) {
    const x=expected[role], e=evidence[role];
    if (!exact(x,expectedFields)||!exact(e,eventFields)) return deny;
    if (!expectedFields.every(k=>id(x[k])&&id(e[k])&&e[k]===x[k]) || x.attempt!==1 ||
        !id(e.review_id) || x.initiator_id===x.reviewer_id ||
        e.role!==role || e.environment_name!==('neon-proof-'+role) ||
        e.decision!=='approved' || e.bypassed!==false ||
        e.prevent_self_review!==true || e.admin_bypass_allowed!==false) return deny;
  }
  if (expected.writer.run_id===expected.verifier.run_id ||
      expected.writer.environment_id===expected.verifier.environment_id ||
      evidence.writer.review_id===evidence.verifier.review_id) return deny;
  return {accepted:true,runtime_verified:false};
}

export {verifyApprovalPair};
