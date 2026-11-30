#!/usr/bin/env bash
# Start een wegwerpomgeving voor de E2E-test: PostgreSQL, demodata en de Radar met nepmodellen.
# Alleen voor Linux, WSL of CI. Er gaat niets naar een modelprovider.
#
#   tests/e2e/start_lokaal.sh          # start alles op poort 8130
#   tests/e2e/reset_db.sh              # zet de database terug naar de startset
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PGBIN="${PGBIN:-$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | tail -1)}"
DATA="${RADAR_E2E_DIR:-/var/tmp/radar-e2e}"
PGPORT="${RADAR_E2E_PGPORT:-55432}"
APPPORT="${RADAR_APP_PORT:-8130}"
PSQL="psql -h 127.0.0.1 -p $PGPORT -U postgres -q"
as_pg() { if [ "$(id -u)" = 0 ]; then su postgres -c "$*"; else sh -c "$*"; fi; }

mkdir -p "$DATA"; [ "$(id -u)" = 0 ] && chown postgres "$DATA"
if [ ! -f "$DATA/pg/PG_VERSION" ]; then
  as_pg "$PGBIN/initdb -D $DATA/pg -U postgres --auth=trust" >/dev/null
fi
as_pg "$PGBIN/pg_ctl -D $DATA/pg -o '-p $PGPORT -k /tmp' -l $DATA/pg.log status" >/dev/null \
  || as_pg "$PGBIN/pg_ctl -D $DATA/pg -o '-p $PGPORT -k /tmp' -l $DATA/pg.log -w start"

# Maak eenmalig de sjabloondatabase met demodata. Een reset kopieert dit sjabloon.
if ! $PSQL -tAc "select 1 from pg_database where datname='radar_seed'" | grep -q 1; then
  $PSQL -c "create database radar_seed"
  RADAR_RESEARCH_DATABASE_URL="postgresql://postgres@127.0.0.1:$PGPORT/radar_seed" RADAR_BACKUP_DIR="$DATA/backups" \
    python3 "$ROOT/scripts/seed_local_demo.py" --local-demo
fi
"$(dirname "$0")/reset_db.sh"

export RADAR_RESEARCH_DATABASE_URL="postgresql://postgres@127.0.0.1:$PGPORT/radar_e2e" RADAR_APP_PORT="$APPPORT" RADAR_BACKUP_DIR="$DATA/backups"
nohup python3 "$ROOT/scripts/serve_local_demo.py" >"$DATA/server.log" 2>&1 &
for _ in $(seq 1 30); do curl -sf "http://127.0.0.1:$APPPORT/" >/dev/null && break; sleep 0.5; done
echo "Radar E2E-omgeving: http://127.0.0.1:$APPPORT/"
