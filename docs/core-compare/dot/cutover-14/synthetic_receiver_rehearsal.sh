#!/usr/bin/env bash
# Sender and receiver have separate databases/transactions in one no-network PostgreSQL.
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
sql -c 'create database synthetic_sender;' -c 'create database synthetic_receiver;'
sender() { sql -d synthetic_sender "$@"; }
receiver() { sql -d synthetic_receiver "$@"; }
sender <<'SQL'
create table local_intent(
 delivery_key text primary key, payload text not null, digest text not null,
 state text not null, receipt uuid, mark_count int not null default 0
);
insert into local_intent(delivery_key,payload,digest,state)
 values ('inventory:32','bounded payload',encode(sha256(convert_to('bounded payload','UTF8')),'hex'),'pending');
SQL
receiver <<'SQL'
create table receiver_effect(delivery_key text primary key,payload text not null);
create table receiver_receipt(delivery_key text primary key,digest text not null,receipt uuid not null);
create function accept_delivery(p_key text,p_payload text,p_digest text) returns uuid
 language plpgsql as $procedure$
declare prior receiver_receipt%rowtype; issued uuid;
begin
 if p_key is null or p_payload is null or p_digest is distinct from
    encode(sha256(convert_to(p_payload,'UTF8')),'hex') then return null; end if;
 perform pg_advisory_xact_lock(hashtextextended(p_key,81471));
 select * into prior from receiver_receipt where delivery_key=p_key;
 if found then
   if prior.digest<>p_digest or not exists(
     select 1 from receiver_effect where delivery_key=p_key and payload=p_payload)
   then return null; end if;
   return prior.receipt;
 end if;
 issued:=gen_random_uuid();
 insert into receiver_effect values(p_key,p_payload);
 insert into receiver_receipt values(p_key,p_digest,issued);
 return issued;
end
$procedure$;
SQL

key=$(sender -Atc 'select delivery_key from local_intent')
payload=$(sender -Atc 'select payload from local_intent')
digest=$(sender -Atc 'select digest from local_intent')
test "$key" = 'inventory:32'
deliver() {
  receiver -qAt -v key="$key" -v body="$1" -v digest="$2" <<'SQL'
select coalesce(accept_delivery(:'key',:'body',:'digest')::text,'denied');
SQL
}
local_pending() {
  test "$(sender -Atc "select state||':'||(receipt is null)||':'||mark_count from local_intent")" = pending:true:0
}
receiver_counts() {
  test "$(receiver -Atc "select (select count(*) from receiver_effect)||':'||(select count(*) from receiver_receipt)")" = 1:1
}

# First worker commits receiver transaction, but deliberately drops its result
# instead of marking sender state. Exit 42 is deliberate, not a crash claim.
(
  first=$(deliver "$payload" "$digest")
  [[ $first =~ ^[0-9a-f-]{36}$ ]] || exit 3
  unset first
  exit 42
) &
first_worker=$!
lost=0
wait "$first_worker" || lost=$?
test "$lost" -eq 42
local_pending
receiver_counts
original=$(receiver -Atc "select r.receipt from receiver_receipt r join receiver_effect e using (delivery_key) where r.delivery_key='inventory:32' and e.payload='bounded payload'")
test -n "$original"
echo 'PASS SYNTHETIC-RECEIVER-1 first worker committed one receiver effect then dropped ACK; separate sender database still pending'

changed='changed payload'
changed_digest=$(printf '%s' "$changed" | sha256sum | cut -d' ' -f1)
test "$(deliver "$changed" "$changed_digest")" = denied
local_pending
receiver_counts
test "$(receiver -Atc "select receipt from receiver_receipt where delivery_key='inventory:32'")" = "$original"
echo 'PASS SYNTHETIC-RECEIVER-1 changed body with the same key denied before any sender mark or second receiver effect'

# A fresh worker process uses fresh sender and receiver SQL connections.
(
  replay=$(deliver "$payload" "$digest")
  test "$replay" = "$original"
  marked=$(sender -qAt -v key="$key" -v digest="$digest" -v receipt="$replay" <<'SQL'
update local_intent set state='sent',receipt=:'receipt'::uuid,mark_count=mark_count+1
 where delivery_key=:'key' and digest=:'digest' and state='pending'
 returning mark_count;
SQL
  )
  test "$marked" = 1
) &
second_worker=$!
test "$first_worker" != "$second_worker"
wait "$second_worker"
receiver_counts
test "$(receiver -Atc "select digest||':'||receipt::text from receiver_receipt where delivery_key='inventory:32'")" = "$digest:$original"
test "$(sender -Atc "select delivery_key||':'||state||':'||mark_count||':'||receipt::text from local_intent")" = "$key:sent:1:$original"
echo 'PASS SYNTHETIC-RECEIVER-1 second worker reused original receipt and marked sender exactly once; receiver effect and receipt counts remain one'
