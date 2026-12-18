#!/usr/bin/env bash
# Disposable two-session contract rehearsal: no real identities or credentials.
set -euo pipefail
work=$(mktemp -d)
db=""
cleanup() {
  local status=$?
  if [[ $status -ne 0 ]]; then cat "$work"/*.log 2>/dev/null || true; fi
  if [[ -n "$db" ]]; then docker rm -f "$db" >/dev/null 2>&1 || true; fi
  rm -rf "$work"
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
  scope_id text primary key, actor text not null, revision int not null,
  fence int not null, expires timestamptz not null, effects int not null
);
create table rehearsal_receipt (
  request_id int primary key, scope_id text not null, fence int not null
);
create function apply_fenced(p_request int, p_actor text, p_scope text,
  p_revision int, p_fence int) returns boolean language plpgsql as $procedure$
begin
  -- A synthetic principal is passed by the trusted harness, not authenticated by this test.
  perform 1 from rehearsal_scope s where s.scope_id=p_scope for update;
  update rehearsal_scope s set effects=s.effects+1,revision=s.revision+1
   where s.scope_id=p_scope and s.actor=p_actor and s.revision=p_revision
     and s.fence=p_fence and s.expires>clock_timestamp();
  if not found then return false; end if;
  insert into rehearsal_receipt values(p_request,p_scope,p_fence);
  return true;
end
$procedure$;
insert into rehearsal_scope values ('scope-A','actor-A',1,9,clock_timestamp()+interval '1 hour',0);
SQL

sql -At >"$work/holder.log" 2>&1 <<'SQL' &
set application_name='dot-fence-holder';
begin;
update rehearsal_scope set fence=10,expires=clock_timestamp()+interval '1 hour'
 where scope_id='scope-A' and fence=9;
select pg_sleep(6);
commit;
SQL
holder=$!
holding=false
for _ in {1..35}; do
  if [[ "$(sql -Atc "select count(*) from pg_stat_activity where application_name='dot-fence-holder' and wait_event='PgSleep'")" == 1 ]]; then holding=true; break; fi
  sleep 0.1
done
test "$holding" = true

sql -At >"$work/waiter.log" 2>&1 <<'SQL' &
set application_name='dot-fence-waiter';
set lock_timeout='15s';
select 'before_transfer_fence='||fence::text from rehearsal_scope where scope_id='scope-A';
select 'old_fence_accepted='||apply_fenced(51,'actor-A','scope-A',1,9)::text;
SQL
waiter=$!
observed=false
for _ in {1..35}; do
  if [[ "$(sql -Atc "select count(*) from pg_stat_activity where application_name='dot-fence-waiter' and wait_event_type='Lock'")" == 1 ]]; then observed=true; break; fi
  sleep 0.1
done
test "$observed" = true
wait "$waiter"
wait "$holder"
cat "$work/waiter.log"
grep -qx 'before_transfer_fence=9' "$work/waiter.log"
grep -qx 'old_fence_accepted=false' "$work/waiter.log"

sql <<'SQL'
do $check$
begin
 if not exists(select 1 from rehearsal_scope where scope_id='scope-A' and actor='actor-A'
               and revision=1 and fence=10 and expires>clock_timestamp() and effects=0)
    or exists(select 1 from rehearsal_receipt)
 then raise exception 'takeover or stale-fence denial invariant failed'; end if;
end
$check$;
SQL
sql -Atc "select 'latest_fence_accepted='||apply_fenced(52,'actor-A','scope-A',1,10)::text" >"$work/positive.log"
grep -qx 'latest_fence_accepted=true' "$work/positive.log"
sql <<'SQL'
do $check$
begin
 if not exists(select 1 from rehearsal_scope where scope_id='scope-A' and actor='actor-A'
               and revision=2 and fence=10 and effects=1)
    or (select count(*) from rehearsal_receipt)<>1
    or not exists(select 1 from rehearsal_receipt where request_id=52 and scope_id='scope-A' and fence=10)
 then raise exception 'positive control effect/receipt invariant failed'; end if;
end
$check$;
SQL
echo 'PASS STALE-FENCE-1 waiter blocked on takeover; same principal with old fence and fresh ID denied under valid new lease; zero effect/receipt'
echo 'PASS STALE-FENCE-1 same principal with current fence and fresh ID produced exactly one effect and one matching receipt'
