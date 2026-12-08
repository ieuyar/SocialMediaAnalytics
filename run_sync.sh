#!/bin/bash
# Runs every platform sync, then rebuilds dashboard_data.csv. Used by the daily schedule,
# and fine to run by hand: ./run_sync.sh
set -u
cd "$(dirname "$0")"
mkdir -p logs
LOG="logs/sync-$(date +%Y-%m-%d).log"
PY="${PYTHON:-$(cat .python-path 2>/dev/null || command -v python3)}"

{
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') ==="
  ok=1
  # One block per platform.
  # TikTok: the personal login (tiktok/sync.py), the business one (tiktok/business.py), or both
  if [ -f .tokens/tiktok.json ]; then "$PY" tiktok/sync.py || ok=0; fi
  if [ -f .tokens/tiktok_business.json ]; then "$PY" tiktok/business.py || ok=0; fi
  # Instagram: recent posts daily, every post on Sundays. Skipped until meta/login.py has been run.
  if [ -f .tokens/meta.json ]; then
    if [ "$(date +%u)" -eq 7 ]; then "$PY" meta/instagram.py --full || ok=0; else "$PY" meta/instagram.py || ok=0; fi
    if [ "$(date +%u)" -eq 7 ]; then "$PY" meta/facebook.py --full || ok=0; else "$PY" meta/facebook.py || ok=0; fi
    "$PY" meta/followers.py || ok=0
  fi
  # Threads: skipped until threads/sync.py login has been run
  if [ -f .tokens/threads.json ]; then
    if [ "$(date +%u)" -eq 7 ]; then "$PY" threads/sync.py --full || ok=0; else "$PY" threads/sync.py || ok=0; fi
  fi
  # YouTube: skipped until youtube/sync.py login has been run
  if [ -f .tokens/youtube.json ]; then "$PY" youtube/sync.py || ok=0; fi
  # Rebuild even if one platform failed, so the others stay current
  "$PY" build_dashboard_data.py || ok=0
  if [ "$ok" -eq 1 ]; then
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
  osascript -e 'display notification "Open logs/ in SocialMediaAnalytics for details" with title "Social media sync failed"' || true
fi
exit "$status"
