export function createClaimAdapter({ Pool, databaseUrl, allowedHost }) {
 if (typeof Pool !== "function" || typeof databaseUrl !== "string" ||
     typeof allowedHost !== "string" || !/^[a-z0-9.-]+\.neon\.tech$/i.test(allowedHost))
   throw new TypeError("eta_claim_configuration_invalid");
 const uri = new URL(databaseUrl);
 if (!["postgres:","postgresql:"].includes(uri.protocol) || uri.hostname !== allowedHost ||
     uri.username !== "dot_eta_worker_login" || uri.pathname !== "/neondb" ||
     !uri.password || uri.port && uri.port !== "5432" || uri.hash ||
     [...uri.searchParams.keys()].some(k => k !== "sslmode") ||
     uri.searchParams.getAll("sslmode").length > 1 ||
     ![null,"verify-full"].includes(uri.searchParams.get("sslmode")))
   throw new TypeError("eta_claim_connection_not_scoped");
 // Never fall back to DATABASE_URL or rely on connection-string TLS precedence.
 uri.search = "";
 const pool = new Pool({
   connectionString:uri.toString(), ssl:{rejectUnauthorized:true},
   max:1, allowExitOnIdle:true, idleTimeoutMillis:2000,
   connectionTimeoutMillis:1800, query_timeout:4500, statement_timeout:3000,
   application_name:"doti-neon-eta-claim",
 });
 pool.on("error", () => {});
 return async function claimDue(slot) {
   const started = await pool.query({
    text:"SELECT decision, to_char(next_at AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS.MS\"Z\"') AS next_at, owner_event FROM dot_auto_eta.try_claim($1::timestamptz)",
    values:[slot],
   }); // implicit transaction; only a returned committed claim may proceed
   return started.rows;
 };
}
