#!/bin/bash
# Runs the TikTok sync and rebuilds dashboard_data.csv. Used by the daily schedule,
# and fine to run by hand: ./run_sync.sh
set -u
cd "$(dirname "$0")"
mkdir -p logs
LOG="logs/sync-$(date +%Y-%m-%d).log"
PY="${PYTHON:-$(cat .python-path 2>/dev/null || command -v python3)}"

{
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') ==="
  if "$PY" tiktok_sync.py && "$PY" build_dashboard_data.py; then
    echo "OK"
    status=0
  else
    echo "FAILED"
    status=1
  fi
} >> "$LOG" 2>&1

# Keep 60 days of logs
find logs -name 'sync-*.log' -mtime +60 -delete 2>/dev/null

if [ "$status" -ne 0 ] && command -v osascript >/dev/null; then
  osascript -e 'display notification "Open logs/ in TiktokAnalytics for details" with title "Social sync failed"' || true
fi
exit "$status"
