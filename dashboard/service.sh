#!/bin/bash
# Keep the dashboard running in the background on this Mac (launchd): it starts at login,
# comes back if it stops, and doesn't need a Terminal window.
#   ./dashboard/service.sh install [PORT] [--lan]   default port 8000; --lan also serves your phone on the same Wi-Fi
#   ./dashboard/service.sh restart                  after a git pull that changed serve.py
#   ./dashboard/service.sh remove                   stop it and don't start it at login any more
#   ./dashboard/service.sh status                   is it running, and where
set -eu
cd "$(dirname "$0")/.."
REPO="$(pwd)"
LABEL="com.socialmediaanalytics.dashboard"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

case "${1:-}" in
  install)
    PORT=8000; LAN=""
    for a in "${@:2}"; do
      case "$a" in
        --lan) LAN="<string>--lan</string>" ;;
        *[!0-9]*|"") echo "Unknown option: $a"; exit 1 ;;
        *) PORT="$a" ;;
      esac
    done
    PY="$(command -v python3)"
    mkdir -p "$HOME/Library/LaunchAgents" logs
    cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array><string>$PY</string><string>-u</string><string>$REPO/dashboard/serve.py</string><string>--no-browser</string><string>--port</string><string>$PORT</string>$LAN</array>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$REPO/logs/dashboard.log</string>
  <key>StandardErrorPath</key><string>$REPO/logs/dashboard.log</string>
</dict>
</plist>
EOF
    launchctl bootout "$DOMAIN" "$PLIST" 2>/dev/null || true
    launchctl bootstrap "$DOMAIN" "$PLIST"
    sleep 2
    if curl -s -o /dev/null "http://localhost:$PORT/"; then
      echo "Running: http://localhost:$PORT/ (starts by itself at login from now on)"
    else
      echo "Installed, but nothing answers on port $PORT yet. If another dashboard or an old serve.py is"
      echo "using it, stop that or pick another port. Details: tail logs/dashboard.log"
    fi
    ;;
  restart)
    launchctl kickstart -k "$DOMAIN/$LABEL" && echo "Restarted."
    ;;
  remove)
    launchctl bootout "$DOMAIN" "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    echo "Removed: the dashboard no longer runs in the background."
    ;;
  status)
    if [ ! -f "$PLIST" ]; then echo "Not installed. Run: ./dashboard/service.sh install"; exit 0; fi
    PORT="$(grep -A1 '<string>--port</string>' "$PLIST" | tail -1 | sed 's/.*<string>\(.*\)<\/string>.*/\1/')"
    if curl -s -o /dev/null "http://localhost:$PORT/"; then echo "Running: http://localhost:$PORT/"; else echo "Installed but not answering on port $PORT."; fi
    [ -f logs/dashboard.log ] && { echo "--- logs/dashboard.log"; tail -n 8 logs/dashboard.log; }
    ;;
  *)
    sed -n '2,8p' "$0"; exit 1 ;;
esac
