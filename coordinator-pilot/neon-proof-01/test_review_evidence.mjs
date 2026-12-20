import {verifyApprovalPair} from './verify_review_evidence.mjs';
const total=(()=>{const pins={
  writer:{environment_id:101,run_id:201,attempt:1,initiator_id:301,reviewer_id:401},
  verifier:{environment_id:102,run_id:202,attempt:1,initiator_id:301,reviewer_id:401},
};
const witness=Object.fromEntries(['writer','verifier'].map((role,i)=>[role,{
  ...pins[role],role,environment_name:'neon-proof-'+role,review_id:501+i,
  decision:'approved',bypassed:false,prevent_self_review:true,admin_bypass_allowed:false,
}]));
let total=0;
function check(expected,evidence,result) {
  const got=verifyApprovalPair(expected,evidence);
  if(got.accepted!==result || got.runtime_verified!==false) throw new Error('unexpected decision '+total);
  total++;
}
check(pins,witness,true);
for (const [field,value] of [
 ['reviewer_id',999],['initiator_id',401],['environment_id',102],['run_id',202],['attempt',2],
 ['attempt',true],['role','verifier'],['environment_name','neon-proof-verifier'],
 ['decision','pending'],['bypassed',true],['prevent_self_review',false],['admin_bypass_allowed',true],
 ['review_id',502],
]) {
  check(pins,{...witness,writer:{...witness.writer,[field]:value}},false);
}
let x={...witness.writer};delete x.bypassed;check(pins,{...witness,writer:x},false);
check(pins,{writer:witness.writer},false);
for (const [field,value] of [['reviewer_id',301],['attempt',2],['run_id',202],['environment_id',102]]) {
  check({...pins,writer:{...pins.writer,[field]:value}},{...witness,writer:{...witness.writer,[field]:value}},false);
}
return total;
})();
console.log(total+'/'+total+' synthetic approval cases passed');
