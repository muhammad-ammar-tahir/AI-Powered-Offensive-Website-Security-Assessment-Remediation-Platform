-- Fresh release database only. The cluster bootstrap user never runs the API.
\set ON_ERROR_STOP on
\getenv app_password AEGIS_DB_PASSWORD
CREATE ROLE aegis LOGIN PASSWORD :'app_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE aegis_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
REVOKE CREATE ON SCHEMA public FROM PUBLIC, aegis;
GRANT USAGE, CREATE ON SCHEMA public TO aegis_owner;
SET ROLE aegis_owner;
\ir schema.sql.inc
\ir grants.sql.inc
RESET ROLE;
