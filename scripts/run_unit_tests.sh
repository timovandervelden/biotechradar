#!/usr/bin/env bash
# Draai alle unittests, inclusief de PostgreSQL-tests, tegen een wegwerpdatabase.
# Alleen voor Linux, WSL of CI. Er gaat niets naar een modelprovider, de VPS of Cloudflare.
#
#   scripts/run_unit_tests.sh                       # alle tests
#   scripts/run_unit_tests.sh -k storage_budget     # extra argumenten gaan naar unittest
#   RADAR_TEST_DATABASE_URL=postgresql://... scripts/run_unit_tests.sh   # gebruik een eigen testdatabase
#
# Zonder RADAR_TEST_DATABASE_URL start het script een eigen PostgreSQL op poort 55433
# (map: /var/tmp/radar-unit-tests) en stopt die daarna weer.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [ -z "${RADAR_TEST_DATABASE_URL:-}" ]; then
  PGBIN="${PGBIN:-$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | tail -1)}"
  [ -n "$PGBIN" ] || { echo "PostgreSQL ontbreekt. Installeer postgresql of zet RADAR_TEST_DATABASE_URL." >&2; exit 1; }
  DATA="${RADAR_UNIT_DIR:-/var/tmp/radar-unit-tests}"
  PGPORT="${RADAR_UNIT_PGPORT:-55433}"
  as_pg() { if [ "$(id -u)" = 0 ]; then su postgres -c "$*"; else sh -c "$*"; fi; }

  mkdir -p "$DATA"; [ "$(id -u)" = 0 ] && chown postgres "$DATA"
  [ -f "$DATA/pg/PG_VERSION" ] || as_pg "$PGBIN/initdb -D $DATA/pg -U postgres --auth=trust" >/dev/null
  as_pg "$PGBIN/pg_ctl -D $DATA/pg -o '-p $PGPORT -k /tmp' -l $DATA/pg.log -w start" >/dev/null
  trap 'as_pg "$PGBIN/pg_ctl -D $DATA/pg -m fast stop" >/dev/null' EXIT
  psql -h 127.0.0.1 -p "$PGPORT" -U postgres -q -tAc "select 1 from pg_database where datname='radar_test'" | grep -q 1 \
    || psql -h 127.0.0.1 -p "$PGPORT" -U postgres -q -c "create database radar_test"
  export RADAR_TEST_DATABASE_URL="postgresql://postgres@127.0.0.1:$PGPORT/radar_test"
fi

# De tests maken zelf wegwerpdatabases aan en ruimen die op. Alleen een lokale testdatabase is toegestaan.
export RADAR_TEST_DATABASE_ISOLATED=1
python3 -m unittest discover -s tests "$@"
