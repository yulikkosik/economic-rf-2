\set ON_ERROR_STOP on
-- Review only. Execute once later as the approved admin on the dedicated proof DB only.
-- No credentials. The admin separately enables LOGIN and provisions scoped passwords.
BEGIN;
CREATE ROLE neon_proof_writer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE neon_proof_verifier NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;

CREATE SCHEMA neon_proof_01;
REVOKE ALL ON SCHEMA neon_proof_01 FROM PUBLIC;
GRANT USAGE ON SCHEMA neon_proof_01 TO neon_proof_writer, neon_proof_verifier;

CREATE TABLE neon_proof_01.receipt (
  nonce text PRIMARY KEY CHECK (nonce ~ '^[0-9a-f]{32}$'),
  payload_digest text NOT NULL CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
  receipt uuid NOT NULL UNIQUE DEFAULT pg_catalog.gen_random_uuid()
);
REVOKE ALL ON TABLE neon_proof_01.receipt FROM PUBLIC;
GRANT INSERT (nonce, payload_digest) ON neon_proof_01.receipt TO neon_proof_writer;
GRANT SELECT (receipt) ON neon_proof_01.receipt TO neon_proof_writer;
GRANT SELECT (nonce, payload_digest, receipt) ON neon_proof_01.receipt TO neon_proof_verifier;
-- CONNECT explicitly; any project-wide PUBLIC restrictions are a separate admin policy.
SELECT format('GRANT CONNECT ON DATABASE %I TO neon_proof_writer, neon_proof_verifier', current_database()) \gexec
COMMIT;
