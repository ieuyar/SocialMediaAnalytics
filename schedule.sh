#!/bin/bash
# Install or remove the daily sync on this Mac (launchd).
#   ./schedule.sh install [HH:MM]   run every day at HH:MM (default 07:15)
#   ./schedule.sh remove            stop the daily sync
#   ./schedule.sh status            show whether it's installed and the last log
set -eu
cd "$(dirname "$0")"
REPO="$(pwd)"
LABEL="com.etemvisuals.socialsync"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

case "${1:-}" in
  install)
    TIME="${2:-07:15}"
    HOUR=$((10#${TIME%%:*})); MIN=$((10#${TIME##*:}))
    command -v python3 > .python-path
    chmod +x run_sync.sh
    mkdir -p "$HOME/Library/LaunchAgents" logs
    cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>/bin/bash</string><string>$REPO/run_sync.sh</string></array>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>$HOUR</integer><key>Minute</key><integer>$MIN</integer></dict>
  <key>StandardOutPath</key><string>$REPO/logs/launchd.log</string>
  <key>StandardErrorPath</key><string>$REPO/logs/launchd.log</string>
</dict>
</plist>
EOF
    launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
    launchctl bootstrap "gui/$(id -u)" "$PLIST"
    printf "Installed: runs daily at %02d:%02d (or when the Mac next wakes, if it was asleep).\n" "$HOUR" "$MIN"
    echo "Python: $(cat .python-path)"
    ;;
  remove)
    launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    echo "Removed the daily sync."
    ;;
  status)
    if [ -f "$PLIST" ]; then echo "Installed ($PLIST)"; else echo "Not installed"; fi
    last="$(ls -t logs/sync-*.log 2>/dev/null | head -1 || true)"
    if [ -n "$last" ]; then echo "--- $last"; tail -n 15 "$last"; fi
    ;;
  *)
    sed -n '2,6p' "$0"; exit 1 ;;
esac
