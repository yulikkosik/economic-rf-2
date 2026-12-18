#!/usr/bin/env bash
# One database-only contract, no delivery consumer, external effect, or active network.
set -euo pipefail
work=$(mktemp -d)
db=""
cleanup() {
  local status=$?
  if [[ $status -ne 0 ]]; then cat "$work"/*.log 2>/dev/null || true; fi
  if [[ -n "$db" ]]; then docker rm -fv "$db" >/dev/null 2>&1 || true; fi
  rm -rf "$work"
}
trap cleanup EXIT
db=$(docker run --detach --rm --network none -e POSTGRES_PASSWORD=ephemeral_test_only postgres:16.16)
sql() { docker exec -i "$db" psql -X -U postgres -v ON_ERROR_STOP=1 "$@"; }
ready=false
for _ in {1..35}; do
  if [[ "$(docker exec "$db" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1 && sql -Atc 'select 1' 2>/dev/null || true)" == 1 ]]; then
    ready=true; break
  fi
  sleep 1
done
test "$ready" = true
sql -Atc 'select version()'
test "$(sql -Atc "select current_setting('fsync')||'/'||current_setting('synchronous_commit')")" = on/on
sql <<'SQL'
create table rehearsal_effect (
 request_id int primary key, scope text not null, body text not null
);
create table rehearsal_receipt (
 request_id int primary key, receipt uuid not null, delivery_key text not null, payload_digest text not null
);
create table rehearsal_outbox (
 request_id int primary key, delivery_key text not null,
 receipt uuid not null, payload text not null, payload_digest text not null,
 state text not null check(state='pending'),
 constraint outbox_delivery_key_unique unique(delivery_key)
);
insert into rehearsal_outbox values (99,'inventory:31','00000000-0000-0000-0000-000000000099',
 'collision fixture',encode(sha256(convert_to('collision fixture','UTF8')),'hex'),'pending');

create function apply_atomic(p_id int,p_scope text,p_body text) returns uuid
 language plpgsql as $procedure$
declare
 k text:=p_scope||':'||p_id::text;
 digest_now text:=encode(sha256(convert_to(p_body,'UTF8')),'hex');
 issued uuid:=gen_random_uuid();
begin
 insert into rehearsal_effect values(p_id,p_scope,p_body);
 insert into rehearsal_receipt values(p_id,issued,k,digest_now);
 raise notice 'state and receipt staged before outbox for request %', p_id;
 insert into rehearsal_outbox values(p_id,k,issued,p_body,digest_now,'pending');
 return issued;
end
$procedure$;
SQL

if sql >"$work/forced.log" 2>&1 <<'SQL'
begin;
select apply_atomic(31,'inventory','must never persist');
commit;
SQL
then
  echo 'unexpectedly committed forced-conflict transaction'; exit 1
fi
grep -Fq 'state and receipt staged before outbox for request 31' "$work/forced.log"
grep -Fq 'violates unique constraint "outbox_delivery_key_unique"' "$work/forced.log"
# Separate DB connection, after the failed writer disconnected.
test "$(sql -Atc "select (select count(*) from rehearsal_effect)||':'||(select count(*) from rehearsal_receipt)||':'||(select count(*) from rehearsal_outbox)")" = 0:0:1
test "$(sql -Atc "select request_id||':'||payload||':'||receipt::text from rehearsal_outbox where delivery_key='inventory:31'")" = '99:collision fixture:00000000-0000-0000-0000-000000000099'
test "$(sql -Atc 'select count(*) from rehearsal_outbox where request_id=31')" = 0
echo 'PASS OUTBOX-ATOMIC-1 forced unique conflict after staged state and receipt; new session found zero partial rows and intact collision fixture'

sql >"$work/positive.log" 2>&1 <<'SQL'
begin;
select apply_atomic(32,'inventory','bounded payload');
commit;
SQL
grep -qx 'COMMIT' "$work/positive.log"
test "$(sql -Atc "select (select count(*) from rehearsal_effect)||':'||(select count(*) from rehearsal_receipt)||':'||(select count(*) from rehearsal_outbox)")" = 1:1:2
test "$(sql -Atc "select count(*) from rehearsal_effect e join rehearsal_receipt r using(request_id) join rehearsal_outbox o using(request_id) where e.request_id=32 and e.scope='inventory' and e.body='bounded payload' and o.payload=e.body and o.state='pending' and o.delivery_key='inventory:32' and r.delivery_key=o.delivery_key and r.receipt=o.receipt and r.payload_digest=o.payload_digest and o.payload_digest=encode(sha256(convert_to('bounded payload','UTF8')),'hex')")" = 1
echo 'PASS OUTBOX-ATOMIC-1 separate observer found exactly one committed state/receipt/pending intent triple with matching stable key and payload digest'
