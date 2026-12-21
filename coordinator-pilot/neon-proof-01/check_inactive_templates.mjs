// Offline exact-format guard for the two reviewed #62 examples. Not a deployment gate.
const PIN = 'e0a6c40ca3d9671ce471e48c0255a32a22e21f9b';
function issues(role, text) {
 const out=[];
 if (!['writer','verifier'].includes(role)) return ['role'];
 const lines=text.split('\n');
 const one=(pattern)=>lines.filter(line=>pattern.test(line)).length===1;
 const exact=(line)=>lines.filter(x=>x===line).length===1;
 if (!one(/^          ref: [a-f0-9]{40}$/)||!exact('          ref: '+PIN)
     ||!exact('          [[ "$(git rev-parse HEAD)" == '+PIN+' ]]')) out.push('pin');
 if (!one(/^    environment:/)||!exact('    environment: neon-proof-'+role)) out.push('environment');
 if (!exact('    branches: [dot/neon-proof-run-01]')
     ||!one(/^    paths:/)
     ||!exact("    paths: ['.github/workflows/neon-proof-"+role+"-01.yml']")) out.push('scope');
 if (!exact('          persist-credentials: false')) out.push('checkout');
 if (!lines.some(l=>l.includes("github.run_attempt == 1")&&l.includes("github.ref == 'refs/heads/dot/neon-proof-run-01'"))) out.push('retry');
 for (const secret of ['HOST','DB','PASSWORD']) {
   const key='NEON_PROOF_'+secret;
   if (!one(new RegExp('^\\s*'+key+':'))
       ||!exact('          '+key+': ${{ secrets.'+key+' }}')) out.push('scoped-'+secret);
 }
 const modePrefix='          python3 -I -B coordinator-pilot/neon-proof-01/probe.py ';
 if (lines.filter(l=>l.startsWith(modePrefix)).length!==1
     ||!lines.some(l=>l.startsWith(modePrefix+role+' --nonce '))) out.push('entrypoint');
 return out;
}

import {readFileSync} from 'node:fs';
for (const role of ['writer','verifier']) {
 const f=new URL('./neon-proof-'+role+'-01.yml.example',import.meta.url);
 const found=issues(role,readFileSync(f,'utf8'));
 if(found.length){console.error(role+': '+found.join(', '));process.exitCode=1;}
 else console.log(role+': offline template checks passed');
}
