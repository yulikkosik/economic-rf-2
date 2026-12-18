#!/usr/bin/env bash
# Disposable PostgreSQL identity-boundary rehearsal, no real credentials or network.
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
db=$(docker run --detach --rm --network none -e POSTGRES_PASSWORD=ephemeral_admin_only \
  -e POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256 postgres:16.16)
root_sql() { docker exec -i "$db" psql -X -U postgres -v ON_ERROR_STOP=1 "$@"; }
login() {
  local principal=$1 password=$2
  shift 2
  docker exec -i -e "PGPASSWORD=$password" "$db" \
    psql -X -w -h 127.0.0.1 -U "$principal" -d postgres -v ON_ERROR_STOP=1 "$@"
}
ready=false
for _ in {1..40}; do
  if [[ "$(docker exec "$db" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1 && root_sql -Atc 'select 1' 2>/dev/null || true)" == 1 ]]; then
    ready=true; break
  fi
  sleep 1
done
test "$ready" = true
root_sql -Atc 'select version()'
root_sql <<'SQL'
set password_encryption='scram-sha-256';
create role auth_writer login nosuperuser nobypassrls password 'ephemeral_writer_only';
create role auth_reviewer login nosuperuser nobypassrls password 'ephemeral_reviewer_only';
create schema auth_lab authorization postgres;
revoke all on schema auth_lab from public;
grant usage on schema auth_lab to auth_writer,auth_reviewer;
create table auth_lab.principal (actor text primary key, purpose text not null);
insert into auth_lab.principal values ('auth_writer','writer'),('auth_reviewer','reviewer');
create table auth_lab.approval (
 request_id int primary key, writer text not null, reviewer text not null,
 check (writer<>reviewer)
);
create table auth_lab.effect (request_id int primary key, writer text not null);
create table auth_lab.receipt (
 request_id int primary key, writer text not null, reviewer text not null,
 receipt uuid not null, check (writer<>reviewer)
);
create function auth_lab.approve(p_request int,p_writer text,p_claim text)
 returns boolean language plpgsql security definer set search_path=pg_catalog,auth_lab,pg_temp as $procedure$
begin
 if p_claim is distinct from session_user::text or p_writer is not distinct from session_user::text
    or not exists(select 1 from auth_lab.principal where actor=session_user::text and purpose='reviewer')
    or not exists(select 1 from auth_lab.principal where actor=p_writer and purpose='writer')
 then return false; end if;
 insert into auth_lab.approval values(p_request,p_writer,session_user::text) on conflict do nothing;
 return found;
end
$procedure$;
create function auth_lab.apply(p_request int,p_claim text,p_claim_role text)
 returns boolean language plpgsql security definer set search_path=pg_catalog,auth_lab,pg_temp as $procedure$
declare review auth_lab.approval%rowtype;
begin
 if p_claim is distinct from session_user::text or p_claim_role is distinct from 'writer'
    or not exists(select 1 from auth_lab.principal where actor=session_user::text and purpose='writer')
 then return false; end if;
 select * into review from auth_lab.approval where request_id=p_request for update;
 if not found or review.writer is distinct from session_user::text or review.reviewer=session_user::text
    or exists(select 1 from auth_lab.receipt where request_id=p_request)
 then return false; end if;
 insert into auth_lab.effect values(p_request,session_user::text);
 insert into auth_lab.receipt values(p_request,session_user::text,review.reviewer,gen_random_uuid());
 return true;
end
$procedure$;
revoke all on all tables in schema auth_lab from public,auth_writer,auth_reviewer;
revoke all on all functions in schema auth_lab from public;
grant execute on function auth_lab.approve(int,text,text),auth_lab.apply(int,text,text) to auth_writer,auth_reviewer;
SQL

# Actual TCP logins authenticated by PostgreSQL, never asserted just from input.
test "$(login auth_writer ephemeral_writer_only -Atc 'select session_user')" = auth_writer
test "$(login auth_reviewer ephemeral_reviewer_only -Atc 'select session_user')" = auth_reviewer
if login auth_reviewer ephemeral_writer_only -Atc 'select session_user' >"$work/wrong-password.log" 2>&1; then exit 1; fi
grep -q 'password authentication failed' "$work/wrong-password.log"
if login auth_writer ephemeral_writer_only -Atc 'set role auth_reviewer' >"$work/set-role.log" 2>&1; then exit 1; fi
grep -q 'permission denied' "$work/set-role.log"
for role in auth_writer auth_reviewer; do
  password=ephemeral_writer_only
  if [[ $role == auth_reviewer ]]; then password=ephemeral_reviewer_only; fi
  for statement in "insert into auth_lab.approval values(78,'auth_writer','auth_reviewer')" \
                   "insert into auth_lab.effect values(78,'auth_writer')" \
                   "insert into auth_lab.receipt values(78,'auth_writer','auth_reviewer',gen_random_uuid())"; do
    if login "$role" "$password" -Atc "$statement" >"$work/direct-$role.log" 2>&1; then exit 1; fi
    grep -q 'permission denied' "$work/direct-$role.log"
  done
done
test "$(login auth_writer ephemeral_writer_only -Atc "select auth_lab.approve(79,'auth_writer','auth_writer')")" = f
test "$(login auth_writer ephemeral_writer_only -Atc "select auth_lab.approve(79,'auth_writer','auth_reviewer')")" = f
test "$(login auth_reviewer ephemeral_reviewer_only -Atc "select auth_lab.apply(79,'auth_reviewer','writer')")" = f
test "$(login auth_writer ephemeral_writer_only -Atc "select auth_lab.apply(79,'auth_writer','reviewer')")" = f
test "$(login auth_writer ephemeral_writer_only -Atc "select auth_lab.apply(79,'auth_reviewer','writer')")" = f
test "$(login auth_writer ephemeral_writer_only -Atc "select auth_lab.apply(79,'auth_writer','writer')")" = f
test "$(root_sql -Atc "select (select count(*) from auth_lab.approval)||':'||(select count(*) from auth_lab.effect)||':'||(select count(*) from auth_lab.receipt)")" = 0:0:0
echo 'PASS AUTH-BIND-1 real SCRAM role logins; invalid password, SET ROLE, actor/role forgery, self-review and direct table writes denied without approval/effect/receipt'

test "$(login auth_reviewer ephemeral_reviewer_only -Atc "select auth_lab.approve(80,'auth_writer','auth_reviewer')")" = t
test "$(root_sql -Atc "select writer||':'||reviewer from auth_lab.approval where request_id=80")" = auth_writer:auth_reviewer
test "$(login auth_reviewer ephemeral_reviewer_only -Atc "select auth_lab.apply(80,'auth_writer','writer')")" = f
test "$(root_sql -Atc "select (select count(*) from auth_lab.effect)||':'||(select count(*) from auth_lab.receipt)")" = 0:0
test "$(login auth_writer ephemeral_writer_only -Atc "select auth_lab.apply(80,'auth_writer','writer')")" = t
test "$(root_sql -Atc "select r.writer||':'||r.reviewer from auth_lab.receipt r join auth_lab.effect e using(request_id) where r.request_id=80 and e.writer=r.writer")" = auth_writer:auth_reviewer
test "$(root_sql -Atc "select (select count(*) from auth_lab.approval)||':'||(select count(*) from auth_lab.effect)||':'||(select count(*) from auth_lab.receipt)")" = 1:1:1
echo 'PASS AUTH-BIND-1 separate authenticated reviewer persisted; only authorized writer applied one exact effect and one matching receipt'
