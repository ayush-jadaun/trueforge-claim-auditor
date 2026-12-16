#!/usr/bin/env bash
# Pull-mode CD, run by bimaaudit-autodeploy.timer on the VM every 2 minutes.
# Redeploys when origin/main moved AND GitHub CI for that commit succeeded.
# Pause:  touch /opt/bimaaudit/PAUSE   (resume: rm it)   Logs: journalctl -u bimaaudit-autodeploy
set -euo pipefail
BASE=/opt/bimaaudit
SLUG=ayush-jadaun/trueforge-claim-auditor
[ -e "$BASE/PAUSE" ] && { echo "paused ($BASE/PAUSE exists)"; exit 0; }

[ -d "$BASE/repo" ] || git clone -q --bare "https://github.com/$SLUG.git" "$BASE/repo"
git -C "$BASE/repo" fetch -q origin '+refs/heads/main:refs/heads/main'
sha=$(git -C "$BASE/repo" rev-parse main)
[ "$sha" = "$(cat "$BASE/deployed-sha" 2>/dev/null)" ] && exit 0
[ "$sha" = "$(cat "$BASE/failed-sha" 2>/dev/null)" ] && exit 0  # re-run CI = push a new commit

# Unauthenticated API (60 req/h): only called when main moved, so at most 30/h.
runs=$(curl -fsS "https://api.github.com/repos/$SLUG/commits/$sha/check-runs")
verdict=$(jq -r 'if .total_count == 0 then "pending"
  elif any(.check_runs[]; .status != "completed") then "pending"
  elif all(.check_runs[]; .conclusion == "success" or .conclusion == "skipped" or .conclusion == "neutral") then "success"
  else "failure" end' <<<"$runs")
case "$verdict" in
  pending) echo "main=$sha: CI not finished, waiting"; exit 0 ;;
  failure) echo "main=$sha: CI failed, not deploying"; echo "$sha" >"$BASE/failed-sha"; exit 0 ;;
esac

echo "deploying $sha"
# Overwrite tracked files only; .env, case outputs and other untracked files stay.
# ponytail: files deleted in git linger in app/ (same as deploy.sh push); harmless for the Docker build.
git -C "$BASE/repo" archive "$sha" | tar -x -C "$BASE/app"
cd "$BASE/app"
sudo docker compose up -d --build
echo "$sha" >"$BASE/deployed-sha"
echo "deployed $sha"
