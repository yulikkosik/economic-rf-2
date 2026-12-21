import { classifyAdmission } from './dispatcher_admission_candidate.mjs';

// Fixture-only transport protocol. Trust only a single known child executing the
// pinned SQL script, with separate stdout/stderr and a confirmed close event.
// Neither a partial row nor the text COMMIT without a clean close proves success.
// This module does not start psql, open a connection, release delivery, or retry.
export function classifyChildResult(expected, processResult) {
  function hold() { return classifyAdmission(expected, null); }
  if (!processResult || processResult.closed !== true || processResult.timedOut !== false ||
      processResult.truncated !== false || processResult.exitCode !== 0 ||
      processResult.signal !== null || processResult.stderr !== '' ||
      typeof processResult.stdout !== 'string' || processResult.stdout.length > 256) return hold();
  const lines = processResult.stdout.split('\n');
  if (lines.length !== 3 || lines[1] !== 'COMMIT' || lines[2] !== '') return hold();
  const fields = lines[0].split('|');
  if (fields.length !== 5 || fields[0] !== 'D62/1') return hold();
  const [, outcome, requestId, payloadDigest, value] = fields;
  if (outcome === 'receipt') {
    return classifyAdmission(expected, { status: 'receipt', commit: 'confirmed',
      requestId, payloadDigest, receiptId: value });
  }
  if (outcome === 'denied' && value === '-') {
    return classifyAdmission(expected, { status: 'guard_denied', commit: 'not_written',
      requestId, payloadDigest, receiptId: null });
  }
  return hold();
}

export function selfTest() {
  const expected = { requestId: 'TEST-62', payloadDigest: 'a'.repeat(64) };
  const id = '11111111-1111-4111-8111-111111111111';
  const pre = 'D62/1|receipt|'+expected.requestId+'|'+expected.payloadDigest+'|'+id+'\n';
  const ok = { closed: true, timedOut: false, truncated: false, exitCode: 0,
    signal: null, stderr: '', stdout: pre+'COMMIT\n' };
  const h = 'reconcile_read_only';
  const scenarios = [
    [{}, 'committed_receipt'],
    [{stdout: 'D62/1|denied|'+expected.requestId+'|'+expected.payloadDigest+'|-\nCOMMIT\n'}, 'not_admitted'],
    [{stdout: pre}, h],
    [{stdout: 'COMMIT\n'}, h],
    [{stdout: pre+'ROLLBACK\n'}, h],
    [{stdout: pre+'COMMIT\n\n'}, h],
    [{stdout: pre+'COMMIT\r\n'}, h],
    [{stdout: pre+pre+'COMMIT\n'}, h],
    [{stdout: 'BEGIN\n'+pre+'COMMIT\n'}, h],
    [{stdout: ok.stdout.replace('TEST-62', 'OTHER')}, h],
    [{stdout: ok.stdout.replace('a'.repeat(64), 'b'.repeat(64))}, h],
    [{stderr:'WARNING\n'}, h],
    [{exitCode: 3}, h],
    [{exitCode: '0'}, h],
    [{timedOut: true}, h],
    [{truncated: true}, h],
    [{closed: false}, h],
    [{signal: 'SIGTERM'}, h],
    [{stdout: 'x'.repeat(257)}, h],
    [{stdout: ok.stdout.replace('D62/1', 'D62/0')}, h],
  ];
  for (const [patch,want] of scenarios) {
    const got = classifyChildResult(expected,{...ok,...patch});
    if (got.status !== want || got.retry !== false || got.dispatch !== false ||
      (want === 'committed_receipt' ? got.receiptId !== id : 'receiptId' in got)) throw Error('transport scenario failed');
  }
  return scenarios.length;
}
