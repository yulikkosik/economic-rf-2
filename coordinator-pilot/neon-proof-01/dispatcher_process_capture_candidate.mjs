import { spawn } from 'node:child_process';
import assert from 'node:assert/strict';
import { classifyChildResult } from './dispatcher_psql_boundary_candidate.mjs';

const LIMIT = 256;
const decode = bytes => new TextDecoder('utf-8', {fatal:true,ignoreBOM:true}).decode(Buffer.concat(bytes));

// Isolated candidate only: executable and arguments must be fixed by the caller;
// never use a repository comment or user content to choose commands.
// This process wrapper does not connect to a database by itself and never retries.
export function captureProcess(executable, args, input = '', timeoutMs = 5000) {
  if (!Number.isInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 15000 ||
      typeof input !== 'string' || Buffer.byteLength(input) > 16384) throw Error('invalid test input');
  return new Promise(resolve => {
    const stdout=[], stderr=[];
    let outBytes=0, errBytes=0, timer, done=false;
    const invalid={closed:false,timedOut:false,truncated:false,exitCode:null,signal:null,stdout:'',stderr:''};
    function finish(result) {
      if (done) return;
      done=true;
      clearTimeout(timer);
      resolve(result);
    }
    let child;
    try { child=spawn(executable,args,{shell:false,stdio:['pipe','pipe','pipe']}); }
    catch { finish(invalid); return; }
    function stop(flags) {
      try { child.kill('SIGKILL'); } catch {}
      for (const pipe of [child.stdin,child.stdout,child.stderr]) pipe.destroy();
      finish({...invalid,...flags});
    }
    child.stdout.on('data', bytes => {
      outBytes+=bytes.length;
      if(outBytes>LIMIT) stop({truncated:true});
      else stdout.push(bytes);
    });
    child.stderr.on('data', bytes => {
      errBytes+=bytes.length;
      if(errBytes>LIMIT) stop({truncated:true});
      else stderr.push(bytes);
    });
    child.once('error',()=>stop({}));
    child.stdin.once('error',()=>stop({}));
    child.once('close',(exitCode,signal)=>{
      if(done) return;
      try {
        finish({...invalid,closed:true,exitCode,signal,stdout:decode(stdout),stderr:decode(stderr)});
      } catch { finish(invalid); }
    });
    timer=setTimeout(()=>stop({timedOut:true}),timeoutMs);
    child.stdin.end(input);
  });
}

export async function selfTest() {
  const expected={requestId:'CLOUD62',payloadDigest:'b'.repeat(64)};
  const receipt='33333333-3333-4333-8333-333333333333';
  const frame='D62/1|receipt|CLOUD62|'+expected.payloadDigest+'|'+receipt+'\nCOMMIT\n';
  const deny='D62/1|denied|CLOUD62|'+expected.payloadDigest+'|-\nCOMMIT\n';
  const run=(js, timeoutMs, input='')=>captureProcess(process.execPath,['-e',js],input,timeoutMs);
  const h='reconcile_read_only';
  const cases=[
    [run('process.stdout.write('+JSON.stringify(frame)+')'), 'committed_receipt'],
    [run('process.stdin.pipe(process.stdout)',undefined,deny), 'not_admitted'],
    [run('process.stdout.write('+JSON.stringify(frame)+');process.exitCode=3'), h],
    [run('process.stdout.write('+JSON.stringify(frame)+');process.stderr.write("warning")'), h],
    [run('process.stdout.write("x".repeat(4096))'), h],
    [run('process.stderr.write("x".repeat(4096))'), h],
    [run('process.stdout.write('+JSON.stringify(frame)+');setTimeout(()=>{},3000)',700), h],
    [run('process.kill(process.pid,"SIGTERM")'), h],
    [run('process.stdout.write(Buffer.from([255,10]))'), h],
    [captureProcess('/nonexistent/dot-core62-test-command',[]), h],
  ];
  for(const [result,want] of cases) {
    const got=classifyChildResult(expected,await result);
    assert.equal(got.status,want);
    assert.equal(got.retry,false);
    assert.equal(got.dispatch,false);
  }
  assert.equal((await cases[4][0]).truncated,true);
  assert.equal((await cases[5][0]).truncated,true);
  assert.equal((await cases[6][0]).timedOut,true);
  assert.equal((await cases[7][0]).signal,'SIGTERM');
  return cases.length;
}
