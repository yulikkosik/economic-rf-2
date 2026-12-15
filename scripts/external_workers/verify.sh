#!/usr/bin/env bash
set -euo pipefail
provider="$1"
case "$provider" in gitlab|circleci|github) ;; *) echo "unknown provider" >&2; exit 2;; esac
out="$(realpath -m "$2")"
mkdir -p "$out"
node reports/block0051/verify_tables.mjs > "$out/verification.json"
export WORKER_PROVIDER="$provider" WORKER_OUTPUT="$out" SOURCE_SHA="$(git rev-parse HEAD)"
node --input-type=module <<'JS'
import {readFileSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
const out=process.env.WORKER_OUTPUT;
const summary=JSON.parse(readFileSync('reports/block0051/summary.json','utf8'));
const verification=JSON.parse(readFileSync(out+'/verification.json','utf8'));
if(verification.all_passed!==true||verification.files_verified!==10)throw Error('verification failed');
const files=['table1.csv','table1_auxiliary.csv','table2.csv','table3.csv','table4.csv','model_candidates.csv','gaps.csv','quarantine.csv','lineage.csv','summary.json'];
const hashes=Object.fromEntries(files.map(f=>[f,createHash('sha256').update(readFileSync('reports/block0051/'+f)).digest('hex')]));
const result={provider:process.env.WORKER_PROVIDER,source_sha:process.env.SOURCE_SHA,checked_utc:new Date().toISOString(),checks:verification.checks,files_verified:verification.files_verified,filled:summary.catalog_cells,expected:summary.catalog_expected,confirmed:summary.confirmed_cells,core_admissions:0,hashes,scope:'Read-only reproducibility check; no source requests, no data admission, no credentials required.'};
writeFileSync(out+'/result.json',JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify(result,null,2));
JS
