#!/usr/bin/env bash
set -euo pipefail
task="${PALE_TASK:-$(cd "$(dirname "$0")/.." && pwd)}"
exec pale-run replay "$task" --approach "${1:-reference}" --out "${PALE_OUT:-/logs/agent/pale}"
