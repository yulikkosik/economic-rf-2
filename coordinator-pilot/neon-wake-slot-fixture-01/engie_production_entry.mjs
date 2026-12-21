import {S3Client, PutObjectCommand} from "@aws-sdk/client-s3";
import {parseTriggerDelivery} from "@neon/functions/triggers";
import {makeEngieHostedIngress} from "./engie_hosted_ingress.mjs";
import {makeNeonClaimStore} from "./engie_claim_store.mjs";
import {createEngieGitHubTransport} from "./engie_github_transport.mjs";
import {makeWakeFunction} from "./engie_wake_function.mjs";

const endpoint = "https://br-aged-resonance-bh3em6gx.storage.c-10.eu-central-1.aws.neon.tech";
const verifyOccurrence = makeEngieHostedIngress({parseTriggerDelivery, onReject:reason=>console.log("ENGIE_INGRESS_REJECT "+reason)});
const makeResponse = (body, status) => Response.json(body, {status,headers:{"cache-control":"no-store"}});
let client;
function putObject(input) {
  if(!client){
    const accessKeyId=process.env.ENGIE_CLAIM_ACCESS_ID, secretAccessKey=process.env.ENGIE_CLAIM_SECRET;
    if(!accessKeyId || !secretAccessKey) throw new Error("storage credentials missing");
    client=new S3Client({endpoint,region:"eu-central-1",forcePathStyle:true,maxAttempts:1,
      credentials:{accessKeyId,secretAccessKey},
      requestChecksumCalculation:"WHEN_REQUIRED",responseChecksumValidation:"WHEN_REQUIRED"});
  }
  return client.send(new PutObjectCommand(input),{abortSignal:AbortSignal.timeout(4500)});
}
const store=makeNeonClaimStore(putObject);
const wake=makeWakeFunction({verifyOccurrence,atomicClaim:store.atomicClaim,recordResult:store.recordResult,
  postComment:createEngieGitHubTransport({readSecret:()=>process.env.GH_WAKE_TOKEN}),
  makeResponse,log:event=>console.log("ENGIE_REBUILD "+event.decision)});

export default {async fetch(request) {
  if(request.method==="GET" && new URL(request.url).pathname==="/") return makeResponse({state:"ready_for_schedule"},200);
  return wake.fetch(request);
}};
