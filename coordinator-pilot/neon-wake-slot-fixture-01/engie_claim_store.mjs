// Durable claim boundary for the dedicated private bucket. No DB access.
// Inject the official SDK's PutObject wrapper; it must have automatic retries off.
const productionTrigger = "trigger-deb6f8cb-fc0d-48a9-9109-c768f983655c";
const bucket = "engie-wake-claim-probe";
const contentType = "application/json";
function fileKey(key, suffix) {
  if (typeof key !== "string") return null;
  const p=key.split("/");
  if(p.length!==2 || p[0]!==productionTrigger ||
    p[1].length!==24 || !/^\d{4}-\d{2}-\d{2}T\d{2}:[0-5]0:00\.000Z$/.test(p[1])) return null;
  const time=new Date(p[1]);
  if(!Number.isFinite(time.valueOf()) || time.toISOString()!==p[1]) return null;
  return "occurrences/v1/"+p[1]+"/"+suffix+".json";
}
export function makeNeonClaimStore(putObject) {
  if(typeof putObject!=="function") throw new TypeError("missing storage adapter");
  const put = (Key, body) => putObject({Bucket:bucket,Key,Body:JSON.stringify(body),ContentType:contentType,IfNoneMatch:"*"});
  return {
    async atomicClaim(key) {
      const path=fileKey(key,"claim");
      if(!path)return {state:"rejected",key};
      try {
        const response=await put(path,{schema:1});
        return {state:response?.$metadata?.httpStatusCode===200?"won":"uncertain",key};
      } catch(err) {
        const status=err?.$metadata?.httpStatusCode;
        return {state:status===412?"duplicate":status===409?"conflict":"uncertain",key};
      }
    },
    async recordResult(key, result) {
      const path=fileKey(key,"receipt");
      if(!path || !["published","held"].includes(result?.state))return false;
      const payload=result.state==="published"
        ? (result.confirmed===true && Number.isSafeInteger(result.commentId) && result.commentId>0
          ? {schema:1,state:"published",commentId:result.commentId} : null)
        : (result.confirmed===false && result.reason==="publication_unconfirmed"
          ? {schema:1,state:"held",reason:"publication_unconfirmed"} : null);
      if(!payload)return false;
      try {return (await put(path,payload))?.$metadata?.httpStatusCode===200;}
      catch {return false;}
    }
  };
}
