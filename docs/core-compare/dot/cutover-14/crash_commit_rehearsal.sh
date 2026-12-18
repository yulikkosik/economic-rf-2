#!/usr/bin/env bash
# Disposable whole-PostgreSQL crash contract. No network, host storage or real identities.
set -euo pipefail
work=$(mktemp -d)
db=""
cleanup() {
  local status=$?
  if [[ $status -ne 0 ]]; then
    cat "$work"/*.log 2>/dev/null || true
    if [[ -n "$db" ]]; then docker logs "$db" 2>&1 || true; fi
  fi
  if [[ -n "$db" ]]; then docker rm -fv "$db" >/dev/null 2>&1 || true; fi
  rm -rf "$work"
}
trap cleanup EXIT
# No --rm: restarting this exact container reuses its original anonymous PGDATA volume.
db=$(docker run --detach --network none -e POSTGRES_PASSWORD=ephemeral_test_only postgres:16.16 \
  -c fsync=on -c synchronous_commit=on)
sql() { docker exec -i "$db" psql -X -U postgres -v ON_ERROR_STOP=1 "$@"; }
ready() {
  for _ in {1..40}; do
    # Loopback is private to the no-network container. A temporary initialization postmaster has no TCP.
    if [[ "$(docker exec "$db" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1 && sql -Atc 'select 1' 2>/dev/null || true)" == 1 ]]; then return; fi
    sleep 1
  done
  return 1
}
ready
sql -Atc 'select version()'
system_before=$(sql -Atc "select system_identifier from pg_control_system()")
test -n "$system_before"
test "$(sql -Atc "select current_setting('fsync')||'/'||current_setting('synchronous_commit')")" = on/on
sql <<'SQL'
create table rehearsal_effect (request_id int primary key, payload text not null);
create table rehearsal_receipt (request_id int primary key, receipt uuid not null);
create function apply_crash_rehearsal(p_request int,p_body text) returns uuid
language plpgsql as $procedure$
declare outcome uuid;
begin
  perform pg_advisory_xact_lock(27183,p_request);
  select receipt into outcome from rehearsal_receipt where request_id=p_request;
  if found then return outcome; end if;
  insert into rehearsal_effect values(p_request,p_body);
  outcome:=gen_random_uuid();
  insert into rehearsal_receipt values(p_request,outcome);
  return outcome;
end
$procedure$;
SQL

# Two distinct SQL client sessions: one stages both rows without committing; one
# commits both and then holds back the application-level reply until after a wait.
sql -At >"$work/uncommitted.log" 2>&1 <<'SQL' &
set application_name='dot-crash-uncommitted';
begin;
do $stage$ begin perform apply_crash_rehearsal(73,'staged only'); end $stage$;
select pg_sleep(60);
commit;
select 'UNCOMMITTED_CLIENT_REPLY';
SQL
uncommitted=$!
sql -At >"$work/committed.log" 2>&1 <<'SQL' &
set application_name='dot-crash-committed';
begin;
do $stage$ begin perform apply_crash_rehearsal(74,'committed payload'); end $stage$;
commit;
select pg_sleep(60);
select 'COMMITTED_CLIENT_REPLY';
SQL
committed=$!

barrier=false
for _ in {1..40}; do
  if [[ "$(sql -Atc "select count(*) from pg_stat_activity where application_name in ('dot-crash-uncommitted','dot-crash-committed') and wait_event='PgSleep'")" == 2 ]]; then
    barrier=true; break
  fi
  sleep 0.15
done
test "$barrier" = true
test "$(sql -Atc "select count(*) from rehearsal_effect where request_id=73")" = 0
test "$(sql -Atc "select count(*) from rehearsal_receipt where request_id=73")" = 0
original_receipt=$(sql -Atc "select r.receipt from rehearsal_receipt r join rehearsal_effect e using(request_id) where r.request_id=74 and e.payload='committed payload'")
test -n "$original_receipt"
echo 'PASS CRASH-COMMIT-1 external observer saw the committed pair but neither staged row while both application replies were withheld'

# SIGKILL the container main process (the database server), not a client/backend.
docker kill --signal SIGKILL "$db" >/dev/null
test "$(docker inspect -f '{{.State.Running}}:{{.State.ExitCode}}' "$db")" = false:137
if wait "$uncommitted"; then echo 'uncommitted client returned normally'; exit 1; fi
if wait "$committed"; then echo 'committed client returned normally'; exit 1; fi
if grep -q 'CLIENT_REPLY' "$work/uncommitted.log" "$work/committed.log"; then exit 1; fi

docker start "$db" >/dev/null
ready
test "$(sql -Atc "select system_identifier from pg_control_system()")" = "$system_before"
test "$(sql -Atc "select current_setting('fsync')||'/'||current_setting('synchronous_commit')")" = on/on
docker logs "$db" >"$work/server.log" 2>&1
grep -E 'database system was interrupted|automatic recovery in progress|redo starts at' "$work/server.log"
grep -q 'automatic recovery in progress' "$work/server.log"
echo 'PASS CRASH-COMMIT-1 actual SIGKILL exit 137 and automatic recovery from the same PGDATA'

test "$(sql -Atc "select count(*) from rehearsal_effect where request_id=73")" = 0
test "$(sql -Atc "select count(*) from rehearsal_receipt where request_id=73")" = 0
test "$(sql -Atc "select r.receipt from rehearsal_receipt r join rehearsal_effect e using(request_id) where r.request_id=74 and e.payload='committed payload'")" = "$original_receipt"
test "$(sql -Atc "select apply_crash_rehearsal(74,'committed payload')")" = "$original_receipt"
test "$(sql -Atc "select (select count(*) from rehearsal_effect)||':'||(select count(*) from rehearsal_receipt)")" = 1:1
echo 'PASS CRASH-COMMIT-1 uncommitted pair absent; same committed pair and exact replay receipt; effect and receipt counts stay one'
