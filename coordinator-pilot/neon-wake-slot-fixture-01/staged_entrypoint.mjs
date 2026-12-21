// Staged Neutral entrypoint: this package contains the tested replacement modules.
// It deliberately does not wire GitHub credentials, storage or a live trigger.
const headers={"content-type":"application/json","cache-control":"no-store"};
export default {fetch(request) {
  if (request.method !== "GET") return new Response('{"state":"not_connected"}',{status:405,headers:{...headers,allow:"GET"}});
  return new Response('{"state":"staged","sends_enabled":false}',{status:200,headers});
}};
