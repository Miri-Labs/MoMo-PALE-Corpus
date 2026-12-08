#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PALE_INFRA="${PALE_INFRA:-$REPO_ROOT/../PALE-Infra}"
if [ ! -x "$PALE_INFRA/runner/pale-run" ]; then
  echo "Set PALE_INFRA to your local PALE-Infra checkout (missing $PALE_INFRA/runner/pale-run)" >&2
  exit 1
fi

echo "=== 1. Privacy & secret audit (pii_audit.py) ==="
python3 "$REPO_ROOT/scripts/pii_audit.py" \
  "$REPO_ROOT/lifepacks/momo-personal-agent-dev" \
  "$REPO_ROOT/scripts" \
  "$REPO_ROOT/examples" \
  "$REPO_ROOT/README.md"

cd "$PALE_INFRA"
echo "=== 2. lifepack check (momo-personal-agent-dev) ==="
check_out="$(runner/pale-run lifepack check "$REPO_ROOT/lifepacks/momo-personal-agent-dev")"
echo "$check_out" | grep -E "^problem:|problem\(s\)" || echo "$check_out"
if ! echo "$check_out" | grep -q "0 problem(s)"; then
  echo "FAIL: lifepack check reported problems." >&2
  exit 1
fi

echo "=== 3. pale-run check --all (all tasks) ==="
ok=0
total=0
for task_dir in "$REPO_ROOT"/lifepacks/momo-personal-agent-dev/tasks/*; do
  [ -d "$task_dir" ] || continue
  total=$((total + 1))
  set +e
  runner/pale-run check "$task_dir" --all >/dev/null 2>&1
  rc=$?
  set -e
  if [ "$rc" -eq 0 ] || [ "$rc" -eq 3 ]; then
    ok=$((ok + 1))
  else
    echo "FAIL ($rc): $task_dir" >&2
    runner/pale-run check "$task_dir" --all || true
    exit 1
  fi
done
echo "ALL $ok / $total tasks passed pale-run check --all!"
