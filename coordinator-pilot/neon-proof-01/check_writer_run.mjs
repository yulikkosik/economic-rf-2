const SCOPE = 'yulikkosik/economic-rf-2';
const BRANCH = 'dot/neon-proof-run-01';
const PATH = '.github/workflows/neon-proof-writer-01.yml';
const commitId = v => typeof v === 'string' && /^[a-f0-9]{40}$/.test(v) && v !== '0'.repeat(40);
const numericId = v => typeof v === 'number' && Number.isSafeInteger(v) && v > 0;
const idText = v => typeof v === 'string' && /^[1-9][0-9]{0,15}$/.test(v) && numericId(Number(v));
const object = v => v !== null && typeof v === 'object' && !Array.isArray(v);
function checkWriter(run, jobs, expected) {
 if (!object(expected) || !idText(expected.writer) || !idText(expected.current) ||
     expected.writer === expected.current || !commitId(expected.head)) return 'invalid_control_inputs';
 if (!object(run) || !numericId(run.id) || String(run.id)!==expected.writer ||
     run.repository?.full_name!==SCOPE || run.head_repository?.full_name!==SCOPE ||
     run.path!==PATH || run.head_branch!==BRANCH || run.head_sha!==expected.head ||
     run.event!=='push' || run.run_attempt!==1) return 'writer_binding_mismatch';
 if (run.status!=='completed' || run.conclusion!=='success') return 'writer_not_successful';
 if (!object(jobs) || jobs.total_count!==1 || !Array.isArray(jobs.jobs) || jobs.jobs.length!==1) return 'writer_jobs_ambiguous';
 const job=jobs.jobs[0];
 if (!object(job) || !numericId(job.id) || job.run_id!==run.id || job.name!=='writer' ||
     job.status!=='completed' || job.conclusion!=='success' ||
     (job.head_sha!==undefined && job.head_sha!==run.head_sha) ||
     (job.run_attempt!==undefined && job.run_attempt!==1)) return 'writer_job_mismatch';
 if (!Array.isArray(job.steps)) return 'writer_steps_missing';
 const proof=job.steps.filter(s=>object(s)&&s.name==='Commit one isolated Neon receipt');
 if (proof.length!==1 || proof[0].status!=='completed' || proof[0].conclusion!=='success') return 'writer_step_not_successful';
 return null;
}

import {readFileSync,statSync} from 'node:fs';
function loadJson(path) {
 const st=statSync(path,{throwIfNoEntry:true});
 if (!st.isFile() || st.size<1 || st.size>1048576) throw Error('invalid metadata size');
 return JSON.parse(readFileSync(path,'utf8'));
}
try {
 const [runPath,jobsPath]=process.argv.slice(2);
 if (process.argv.length!==4) throw Error('invalid arguments');
 const fail=checkWriter(loadJson(runPath),loadJson(jobsPath),{
  writer:process.env.WRITER_RUN_ID,current:process.env.GITHUB_RUN_ID,head:process.env.WRITER_HEAD_SHA
 });
 if(fail){console.error('writer provenance blocked: '+fail);process.exitCode=1;}
 else console.log('writer run and successful proof step matched verified GitHub metadata');
} catch {
 console.error('writer provenance blocked: metadata unavailable or unreadable');process.exitCode=1;
}
