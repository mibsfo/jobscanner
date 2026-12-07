#!/bin/bash
# Create a Postgres role + database (default name "jobscanner"), save DATABASE_URL to .env, load the schema.
# Safe to re-run. Options (environment variables):
#   JOBSCANNER_DB=jobscanner_test   use another database/role name (e.g. a second install on the same machine)
#   PGADMIN_URL=postgresql://postgres@localhost:5432/postgres   admin connection if your OS user isn't a superuser
#   PGHOST / PGPORT   for the generated DATABASE_URL (default localhost:5432)
set -euo pipefail
cd "$(dirname "$0")/.."

PSQL="$(command -v psql || true)"
for p in /opt/homebrew/bin/psql /usr/local/bin/psql /Applications/Postgres.app/Contents/Versions/latest/bin/psql; do
  [ -z "$PSQL" ] && [ -x "$p" ] && PSQL="$p"
done
[ -z "$PSQL" ] && { echo "psql not found. Install Postgres (brew install postgresql@16) or add it to PATH."; exit 1; }
echo "Using $PSQL"

DB="${JOBSCANNER_DB:-jobscanner}"
[[ "$DB" =~ ^[a-z_][a-z0-9_]*$ ]] || { echo "JOBSCANNER_DB must be lowercase letters, digits or _"; exit 1; }
HOSTPORT="${PGHOST:-localhost}:${PGPORT:-5432}"
ADMIN="${PGADMIN_URL:-postgresql://${USER}@${HOSTPORT}/postgres}"
"$PSQL" "$ADMIN" -Atqc "select 1" >/dev/null || { echo "Can't connect as admin ($ADMIN). Set PGADMIN_URL."; exit 1; }

# Reuse the password already in .env, else generate one.
PW=""
if [ -f .env ] && grep -q '^DATABASE_URL=' .env; then
  PW="$(grep '^DATABASE_URL=' .env | sed -E "s#.*://${DB}:([^@]*)@.*#\\1#")"
fi
[ -z "$PW" ] || [[ "$PW" == DATABASE_URL* ]] && PW="$(openssl rand -hex 16)"

"$PSQL" "$ADMIN" -v ON_ERROR_STOP=1 -q <<SQL
DO \$\$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$DB') THEN
    CREATE ROLE $DB LOGIN PASSWORD '$PW';
  ELSE
    ALTER ROLE $DB LOGIN PASSWORD '$PW';
  END IF;
END \$\$;
SQL
if ! "$PSQL" "$ADMIN" -Atqc "select 1 from pg_database where datname='$DB'" | grep -q 1; then
  "$PSQL" "$ADMIN" -qc "CREATE DATABASE $DB OWNER $DB"
fi
DBADMIN="$(echo "$ADMIN" | sed -E "s#/[^/?]*(\\?|\$)#/${DB}\\1#")"
"$PSQL" "$DBADMIN" -q -c "ALTER DATABASE $DB OWNER TO $DB" -c "ALTER SCHEMA public OWNER TO $DB" \
  -c "GRANT ALL ON ALL TABLES IN SCHEMA public TO $DB" -c "GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO $DB"

URL="postgresql://${DB}:${PW}@${HOSTPORT}/${DB}"
touch .env
grep -v '^DATABASE_URL=' .env > .env.tmp || true
echo "DATABASE_URL=$URL" >> .env.tmp
mv .env.tmp .env 2>/dev/null || { cat .env.tmp > .env; }
chmod 600 .env

PGOPTIONS="-c client_min_messages=warning" "$PSQL" "$URL" -v ON_ERROR_STOP=1 -q -f db/schema.sql
echo "Database \"$DB\" ready. DATABASE_URL saved to .env"
