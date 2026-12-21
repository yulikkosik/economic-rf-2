// Isolated candidate. Invoked only after authenticated scheduled ingress and a durable claim.
// Secret is read from a separately provided production secret source; not accepted from the request.
const route=Object.freeze({"repository":"yulikkosik/economic-rf-2","pr":63,"url":"https://api.github.com/repos/yulikkosik/economic-rf-2/issues/63/comments"});
async function readLimitedJSON(response) {
  const reader=response.body?.getReader();
  if (!reader) throw new Error("github_response_missing");
  const decoder=new TextDecoder("utf-8",{fatal:true});
  let total=0, text="";
  try {
    while (true) {
      const {value,done}=await reader.read();
      if (done) break;
      total+=value.byteLength;
      if (total>65536) throw new Error("github_response_oversized");
      text+=decoder.decode(value,{stream:true});
    }
    return JSON.parse(text+decoder.decode());
  } finally {
    try {await reader.cancel();} catch {}
  }
}
export function createEngieGitHubTransport({readSecret,http=fetch,deadlineMs=5000}) {
  if (typeof readSecret!=="function" || typeof http!=="function" ||
      !Number.isSafeInteger(deadlineMs) || deadlineMs<100 || deadlineMs>10000) throw new Error("invalid_transport");
  return async (request) => {
    if (request?.repository!==route.repository || request.pr!==route.pr ||
        typeof request.body!=="string" || request.body.length!==42 ||
        !/^ENGIE-WAKE NEON63 \d{4}-\d{2}-\d{2}T\d{2}:[0-5]0:00\.000Z$/.test(request.body))
      throw new Error("invalid_route");
    let token;
    try { token=await readSecret(); } catch {}
    if (typeof token!=="string" || !/^github_pat_[A-Za-z0-9_]{30,250}$/.test(token)) throw new Error("secret_unavailable");
    try {
      const response=await http(route.url,{
        method:"POST",redirect:"error",signal:AbortSignal.timeout(deadlineMs),
        headers:{"Authorization":`Bearer ${token}`,"Content-Type":"application/json",
          "Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2026-03-10"},
        body:JSON.stringify({body:request.body})
      });
      if (response.status!==201) {
        try {await response.body?.cancel();} catch {}
        return {status:response.status};
      }
      const row=await readLimitedJSON(response);
      return {status:201,id:row?.id,authorId:row?.user?.id,url:row?.html_url,body:row?.body};
    } catch {
      throw new Error("github_publication_unconfirmed");
    }
  };
}
