#!/usr/bin/env bash
# Run from the existing VPS checkout. Never discard local changes.
set -euo pipefail
cd /home/radar/projects/biotech-radar-v5a-new
exec 9>/home/radar/.config/biotech-radar-v5a-deploy.lock
flock -n 9 || exit 0
if [ -n "$(git status --porcelain)" ]; then
  echo 'Deployment blocked: checkout has local changes.' >&2
  exit 1
fi
git fetch --quiet origin main:refs/remotes/origin/main
previous=$(git rev-parse HEAD)
target=$(git rev-parse origin/main)
if [ "$previous" = "$target" ]; then exit 0; fi
failed_file=/home/radar/.config/biotech-radar-v5a-deploy.failed
if [ "$(cat "$failed_file" 2>/dev/null)" = "$target" ]; then exit 0; fi
git merge-base --is-ancestor "$previous" "$target" || {
  echo 'Deployment blocked: main is not a forward update.' >&2
  exit 1
}
restarted=false
rollback() {
  echo "Deployment failed; restoring $previous" >&2
  echo "$target" >"$failed_file"
  git switch --detach "$previous"
  if [ "$restarted" = true ]; then
    systemctl --user restart biotech-radar-v5a-new-pipeline.service
  fi
}
trap rollback ERR
git switch --detach "$target"
if ! git diff --quiet "$previous" "$target" -- requirements-new-pipeline.txt; then
  .venv/bin/python -m pip install -r requirements-new-pipeline.txt
fi
.venv/bin/python -m compileall -q src/radar_app scripts/start_radar.py
.venv/bin/python -m unittest tests.test_public_model_budget tests.test_public_gateway
restarted=true
systemctl --user restart biotech-radar-v5a-new-pipeline.service
healthy=false
for attempt in {1..15}; do
  if curl --fail --silent --max-time 4 http://127.0.0.1:8130/api/health >/dev/null; then
    healthy=true
    break
  fi
  sleep 1
done
test "$healthy" = true
trap - ERR
rm -f "$failed_file"
echo "Deployed $target"
