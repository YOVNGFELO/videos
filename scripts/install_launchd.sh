#!/usr/bin/env bash
# Programa el ciclo diario en el Mac con launchd (por defecto 06:15 cada día).
#   bash scripts/install_launchd.sh [HH] [MM]
# Para quitarlo: launchctl unload ~/Library/LaunchAgents/com.yovngfelo.factory.plist
set -euo pipefail
cd "$(dirname "$0")/.."
HOUR="${1:-6}"; MIN="${2:-15}"
DIR="$(pwd)"
PLIST="$HOME/Library/LaunchAgents/com.yovngfelo.factory.plist"
mkdir -p "$HOME/Library/LaunchAgents"
cat >"$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.yovngfelo.factory</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$DIR/scripts/run_daily.sh</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>$HOUR</integer><key>Minute</key><integer>$MIN</integer></dict>
  <key>StandardOutPath</key><string>$DIR/logs/launchd.out</string>
  <key>StandardErrorPath</key><string>$DIR/logs/launchd.err</string>
</dict></plist>
EOF
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "Programado a las $HOUR:$(printf %02d "$MIN") cada día. (El Mac debe estar encendido y con sesión iniciada.)"
