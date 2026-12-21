// Draft sender for the existing GitHub PR 63 Dot receiver. The caller must
// authenticate the Neon event, then provide an atomic, persistent slot claim.
// Never copy Engie's task text: Dot reads the authoritative GitHub queue.
const endpoint = 'https://api.github.com/repos/yulikkosik/economic-rf-2/issues/63/comments';
const idPattern = /^trigger-[a-f0-9-]{36}$/;
const slotPattern = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00\.000Z$/;
const officialAuthor=368142780;
export function createDotSender({expectedTrigger,authorize,claim,token,transport,clock=Date.now}) {
 if(!idPattern.test(expectedTrigger) || [authorize,claim,token,transport,clock].some(x=>typeof x!=="function")) throw new Error("invalid sender dependencies");
 return async request=>{
  let occurrence;
  try { occurrence=await authorize(request); } catch { return "rejected"; }
  const slot=occurrence?.scheduledAt;
  if(occurrence?.allowed!==true || occurrence.triggerId!==expectedTrigger || typeof slot!=="string" || slot.length!==24 || !slotPattern.test(slot))return "rejected";
  const date=new Date(slot);
  if(!Number.isFinite(date.valueOf())||date.toISOString()!==slot)return "rejected";
  const age=clock()-date.valueOf();
  if(!Number.isFinite(age)||age<0||age>120000)return "rejected";
  let auth;
  try { auth=await token(); } catch { return "held_auth"; }
  if(typeof auth!=="string" || !/^github_pat_[A-Za-z0-9_]{30,250}$/.test(auth))return "held_auth";
  try { if(await claim("dot-wake/v1/"+expectedTrigger+"/"+slot)!=="won")return "held_claim"; }
  catch { return "held_claim"; }
  const body="DOT-WAKE NEON63 "+slot;
  try {
   const r=await transport({endpoint,auth,body});
   if(r?.status!==201||r.authorId!==officialAuthor||r.body!==body||!Number.isSafeInteger(r.commentId)||r.commentId<=0)return "held_publication";
   return "published";
  } catch { return "held_publication"; }
 };
}
