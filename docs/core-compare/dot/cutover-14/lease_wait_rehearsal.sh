#!/usr/bin/env bash
# Only a disposable local DB; no network namespace, data mount, production secrets or credentials.
set -euo pipefail
work=$(mktemp -d)
db=""
cleanup() {
  status=$?
  if [[ $status -ne 0 ]]; then cat "$work"/*.log 2>/dev/null || true; fi
  if [[ -n "$db" ]]; then docker rm -f "$db" >/dev/null 2>&1 || true; fi
  rm -rf "$work"
}
trap cleanup EXIT
db=$(docker run --detach --rm --network none -e POSTGRES_PASSWORD=ephemeral_test_only postgres:16.16)
sql() { docker exec -i "$db" psql -X -U postgres -v ON_ERROR_STOP=1 "$@"; }
ready=false
for _ in {1..40}; do
  if [[ "$(sql -Atc "select 1" 2>/dev/null || true)" == 1 ]]; then ready=true; break; fi
  sleep 1
done
if [[ "$ready" != true ]]; then docker logs "$db"; exit 1; fi
sql -Atc 'select version()'
sql <<'SQL'
create table rehearsal_scope (id int primary key, revision int not null, fence int not null,
 expiry timestamptz not null, state text not null);
create table rehearsal_receipt (id int primary key, result text not null);
create function rehearsal_write(k int, expected_revision int, expected_fence int) returns boolean
language plpgsql as $$
begin
  perform 1 from rehearsal_scope r where r.id=k for update;
  update rehearsal_scope r set revision=r.revision+1,state='changed'
   where r.id=k and r.revision=expected_revision and r.fence=expected_fence
     and r.expiry > clock_timestamp();
  if not found then return false; end if;
  insert into rehearsal_receipt values(k,'committed');
  return true;
end
$$;
insert into rehearsal_scope values
  (1,1,9,clock_timestamp()+interval '7 seconds','original'),
  (2,1,9,clock_timestamp()+interval '1 hour','original');
SQL

sql >"$work/holder.log" 2>&1 <<'SQL' &
set application_name='dot-lease-lock-holder';
begin;
select id from rehearsal_scope where id=1 for update;
select pg_sleep_until(expiry+interval '2 seconds') from rehearsal_scope where id=1;
commit;
SQL
holder=$!
lock=false
for _ in {1..35}; do
  if [[ "$(sql -Atc "select count(*) from pg_stat_activity where application_name='dot-lease-lock-holder' and wait_event='PgSleep'")" == 1 ]]; then lock=true; break; fi
  sleep 0.1
done
test "$lock" = true

sql -At >"$work/waiter.log" 2>&1 <<'SQL' &
set application_name='dot-lease-waiter';
set lock_timeout='15s';
begin;
select 'lease_valid_before_wait='||(clock_timestamp()<expiry)::text from rehearsal_scope where id=1;
select 'expired_write='||rehearsal_write(1,1,9)::text;
commit;
SQL
waiter=$!
observed=false
for _ in {1..35}; do
  if [[ "$(sql -Atc "select count(*) from pg_stat_activity where application_name='dot-lease-waiter' and wait_event_type='Lock'")" == 1 ]]; then observed=true; break; fi
  sleep 0.1
done
test "$observed" = true
wait "$waiter"
wait "$holder"
cat "$work/waiter.log"
grep -qx 'lease_valid_before_wait=true' "$work/waiter.log"
grep -qx 'expired_write=false' "$work/waiter.log"
sql <<'SQL'
do $rehearsal$
declare accepted boolean;
begin
  if (select revision<>1 or state<>'original' from rehearsal_scope where id=1)
     or exists(select 1 from rehearsal_receipt where id=1)
  then raise exception 'expired waiter produced an effect'; end if;
  accepted := rehearsal_write(2,1,9);
  if accepted is not true
     or not exists(select 1 from rehearsal_receipt where id=2)
     or (select revision<>2 or state<>'changed' from rehearsal_scope where id=2)
  then raise exception 'positive control failed'; end if;
end
$rehearsal$;
SQL
echo 'PASS lock wait observed; lease valid before wait, expired before UPDATE; zero state/receipt change for expired task'
echo 'PASS positive control with current lease changed state and recorded a receipt in the same transaction'
