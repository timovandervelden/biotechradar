#!/usr/bin/env bash
# Alle controles die een contributor vóór een push draait: lint, kaarten en unittests.
#   scripts/check_all.sh          # alles
#   scripts/check_all.sh --snel   # zonder unittests (geen PostgreSQL nodig)
set -euo pipefail
cd "$(dirname "$0")/.."

ruff check .
python3 scripts/check_transitiekaart.py
python3 scripts/check_contextkaarten.py
[ "${1:-}" = "--snel" ] || scripts/run_unit_tests.sh
