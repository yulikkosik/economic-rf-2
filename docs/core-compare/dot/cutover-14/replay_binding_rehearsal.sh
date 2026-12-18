#!/usr/bin/env bash
# Disposable PostgreSQL contract rehearsal, no actor-auth or production credentials.
set -euo pipefail
db=""
cleanup() {
  if [[ -n "$db" ]]; then docker rm -f "$db" >/dev/null 2>&1 || true; fi
}
trap cleanup EXIT
db=$(docker run --detach --rm --network none -e POSTGRES_PASSWORD=ephemeral_test_only postgres:16.16)
sql() { docker exec -i "$db" psql -X -U postgres -v ON_ERROR_STOP=1 "$@"; }
ready=false
for _ in {1..40}; do
  if [[ "$(sql -Atc 'select 1' 2>/dev/null || true)" == 1 ]]; then ready=true; break; fi
  sleep 1
done
if [[ "$ready" != true ]]; then docker logs "$db"; exit 1; fi
sql -Atc 'select version()'
sql <<'SQL'
create table rehearsal_scope (
  scope_id text primary key, actor text not null, fence int not null,
  expires timestamptz not null, effects int default 0 not null
);
create table rehearsal_receipt (
  request_id int primary key, actor text not null, scope_id text not null,
  operation text not null, body_digest text not null, receipt uuid not null
);
create function apply_rehearsal(p_request int, p_actor text, p_scope text,
  p_op text, p_digest text, p_fence int)
returns uuid language plpgsql as $procedure$
declare prior rehearsal_receipt%rowtype; outcome uuid;
begin
  -- Synthetic identity is assumed established by the caller; this is not an auth test.
  if p_request is null or p_actor is null or p_scope is null or p_op is null
     or p_digest is null or p_digest !~ '^[0-9a-f]{64}$' then return null; end if;
  perform pg_advisory_xact_lock(27182,p_request);
  select * into prior from rehearsal_receipt where request_id=p_request;
  if found then
    -- An immutable matched receipt remains readable after a lease has expired.
    if row(prior.actor,prior.scope_id,prior.operation,prior.body_digest)
       is distinct from row(p_actor,p_scope,p_op,p_digest) then return null; end if;
    return prior.receipt;
  end if;
  if p_op <> 'mutate' then return null; end if;
  perform 1 from rehearsal_scope s where s.scope_id=p_scope for update;
  update rehearsal_scope s set effects=s.effects+1
   where s.scope_id=p_scope and s.actor=p_actor and s.fence=p_fence
     and s.expires>clock_timestamp();
  if not found then return null; end if;
  outcome:=gen_random_uuid();
  insert into rehearsal_receipt values(p_request,p_actor,p_scope,p_op,p_digest,outcome);
  return outcome;
end
$procedure$;

insert into rehearsal_scope(scope_id,actor,fence,expires) values
 ('scope-A','actor-A',9,clock_timestamp()+interval '1 hour'),
 ('scope-B','actor-A',9,clock_timestamp()+interval '1 hour');
create temporary table recorded(receipt uuid not null);
-- Independent statements commit the positive control before lease expiry/replay.
insert into recorded select apply_rehearsal(17,'actor-A','scope-A','mutate',repeat('a',64),9);
update rehearsal_scope set expires=clock_timestamp()-interval '1 second' where scope_id='scope-A';

do $assertions$
declare original uuid; replayed uuid;
begin
 select receipt into strict original from recorded;
 if not exists(select 1 from rehearsal_scope where scope_id='scope-A' and expires<clock_timestamp()) then
   raise exception 'test failed to expire lease';
 end if;
 replayed:=apply_rehearsal(17,'actor-A','scope-A','mutate',repeat('a',64),9);
 if replayed is distinct from original then raise exception 'exact replay did not return original receipt'; end if;
 if apply_rehearsal(17,'actor-A','scope-A','mutate',repeat('b',64),9) is not null
    or apply_rehearsal(17,'actor-B','scope-A','mutate',repeat('a',64),9) is not null
    or apply_rehearsal(17,'actor-A','scope-B','mutate',repeat('a',64),9) is not null
    or apply_rehearsal(17,'actor-A','scope-A','alternate',repeat('a',64),9) is not null
 then raise exception 'mismatched replay exposed a receipt'; end if;
 if apply_rehearsal(18,'actor-A','scope-A','mutate',repeat('a',64),9) is not null then
   raise exception 'new expired write was admitted';
 end if;
 if (select effects from rehearsal_scope where scope_id='scope-A')<>1
    or (select effects from rehearsal_scope where scope_id='scope-B')<>0
    or (select count(*) from rehearsal_receipt)<>1
    or (select receipt from rehearsal_receipt where request_id=17) is distinct from original
 then raise exception 'replay changed effects or receipts'; end if;
end
$assertions$;
SQL
echo 'PASS REPLAY-BINDING-1 exact identity returned original after expiry; one effect and one receipt'
echo 'PASS REPLAY-BINDING-1 changed actor, scope, operation, or digest denied without receipt; fresh expired write denied'
