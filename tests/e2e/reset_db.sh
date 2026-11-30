#!/usr/bin/env bash
# Zet de E2E-database terug naar de startset (kopie van het sjabloon radar_seed).
set -euo pipefail
PGPORT="${RADAR_E2E_PGPORT:-55432}"
psql -h 127.0.0.1 -p "$PGPORT" -U postgres -q \
  -c "drop database if exists radar_e2e with (force)" \
  -c "create database radar_e2e template radar_seed"
