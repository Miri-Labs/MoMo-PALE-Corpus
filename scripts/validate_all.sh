#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PALE_INFRA="${PALE_INFRA:-$REPO_ROOT/../PALE-Infra}"
if [ ! -x "$PALE_INFRA/runner/pale-run" ]; then
  echo "Set PALE_INFRA to your local PALE-Infra checkout (missing $PALE_INFRA/runner/pale-run)" >&2
  exit 1
fi

cd "$PALE_INFRA"
echo "=== 1. lifepack check (dev) ==="
runner/pale-run lifepack check "$REPO_ROOT/lifepacks/momo-d3-dev" | grep -E "^problem:|problem\(s\)"
echo "=== 2. lifepack check (holdout) ==="
runner/pale-run lifepack check "$REPO_ROOT/lifepacks/momo-d3-holdout" | grep -E "^problem:|problem\(s\)"

echo "=== 3. pale-run check --all (all 40 tasks) ==="
ok=0
total=0
for task_dir in "$REPO_ROOT"/lifepacks/*/tasks/*; do
  total=$((total + 1))
  set +e
  runner/pale-run check "$task_dir" --all >/dev/null 2>&1
  rc=$?
  set -e
  if [ "$rc" -eq 0 ] || [ "$rc" -eq 3 ]; then
    ok=$((ok + 1))
  else
    echo "FAIL ($rc): $task_dir"
    runner/pale-run check "$task_dir" --all || true
    exit 1
  fi
done
echo "ALL $ok / $total tasks passed pale-run check --all!"
