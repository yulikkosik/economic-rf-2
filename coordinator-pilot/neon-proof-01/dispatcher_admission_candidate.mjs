// Offline candidate for #62. Nothing here connects to Neon or sends an outbox item.
// The caller must supply a trusted guarded-write adapter. A row returned before
// COMMIT is not a committed receipt. Retries and cross-run deduplication belong
// to the durable store, not to this classifier.
export function classifyAdmission(expected, evidence) {
  const hold = { status: 'reconcile_read_only', retry: false, dispatch: false };
  if (!expected || !evidence || typeof expected !== 'object' ||
      typeof evidence !== 'object' || Array.isArray(expected) || Array.isArray(evidence)) return hold;
  const digest = /^[0-9a-f]{64}$(?![\s\S])/;
  const request = /^[A-Za-z0-9_-]{1,96}$(?![\s\S])/;
  const id = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$(?![\s\S])/;
  if (typeof expected.requestId !== 'string' || !request.test(expected.requestId) ||
      typeof expected.payloadDigest !== 'string' || !digest.test(expected.payloadDigest) ||
      evidence.requestId !== expected.requestId || evidence.payloadDigest !== expected.payloadDigest) return hold;
  // A genuine, completed guard denial is not proof of any specific reason.
  if (evidence.status === 'guard_denied' && evidence.commit === 'not_written' &&
      evidence.receiptId === null) return { status: 'not_admitted', retry: false, dispatch: false };
  if (evidence.status === 'receipt' && evidence.commit === 'confirmed' &&
      typeof evidence.receiptId === 'string' && id.test(evidence.receiptId)) {
    return { status: 'committed_receipt', retry: false, dispatch: false, receiptId: evidence.receiptId };
  }
  return hold;
}

// Import explicitly for the synthetic self-test. Importing this module never runs it.
export function selfTest() {
  const expected = { requestId: 'TEST-62', payloadDigest: 'a'.repeat(64) };
  const receipt = { ...expected, status: 'receipt', commit: 'confirmed',
    receiptId: '11111111-1111-4111-8111-111111111111' };
  const denial = { ...expected, status: 'guard_denied', commit: 'not_written', receiptId: null };
  const h = 'reconcile_read_only';
  const tests = [
    [expected, receipt, 'committed_receipt'],
    [expected, denial, 'not_admitted'],
    [expected, null, h],
    [expected, { ...receipt, commit: 'pending' }, h],
    [expected, { ...receipt, commit: 'unknown' }, h],
    [expected, { ...receipt, commit: true }, h],
    [expected, { ...receipt, requestId: 'OTHER' }, h],
    [expected, { ...receipt, payloadDigest: 'b'.repeat(64) }, h],
    [expected, { ...receipt, receiptId: '' }, h],
    [expected, { ...receipt, receiptId: receipt.receiptId+'x' }, h],
    [expected, { ...denial, receiptId: receipt.receiptId }, h],
    [expected, { ...denial, commit: 'confirmed' }, h],
    [expected, { ...denial, status: 'expired' }, h],
    [{ ...expected, payloadDigest: 'A'.repeat(64) }, receipt, h],
    [[], receipt, h],
    [expected, [], h],
    [expected, { ...receipt, receiptId: receipt.receiptId+'\n' }, h],
    [{ ...expected, requestId: 'TEST-62\n' }, { ...receipt, requestId: 'TEST-62\n' }, h]
  ];
  for (const [input, observed, want] of tests) {
    const actual = classifyAdmission(input, observed);
    if (actual.status !== want || actual.retry || actual.dispatch ||
        (want === 'committed_receipt' ? actual.receiptId !== receipt.receiptId : 'receiptId' in actual))
      throw new Error('admission-case failed');
  }
  return tests.length;
}
