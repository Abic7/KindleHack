#!/bin/sh
# Start the dashboard loop fully detached from KUAL, logging to the USB drive.
DIR=/mnt/us/extensions/dashboard
LOG=$DIR/dashboard.log
if [ -f /tmp/dashboard.pid ]; then kill "$(cat /tmp/dashboard.pid)" 2>/dev/null; rm -f /tmp/dashboard.pid; fi
if [ -f /tmp/dashboard.keypid ]; then kill "$(cat /tmp/dashboard.keypid)" 2>/dev/null; rm -f /tmp/dashboard.keypid; fi
killall waitforkey 2>/dev/null
echo "=== start $(date) ===" > "$LOG"
if command -v setsid >/dev/null 2>&1; then
  echo "launch: setsid" >> "$LOG"
  setsid /bin/sh "$DIR/bin/loop.sh" >> "$LOG" 2>&1 < /dev/null &
elif command -v nohup >/dev/null 2>&1; then
  echo "launch: nohup" >> "$LOG"
  nohup /bin/sh "$DIR/bin/loop.sh" >> "$LOG" 2>&1 < /dev/null &
else
  echo "launch: subshell" >> "$LOG"
  ( trap '' HUP; exec /bin/sh "$DIR/bin/loop.sh" >> "$LOG" 2>&1 < /dev/null ) &
fi
sleep 1
echo "started, pid file: $(cat /tmp/dashboard.pid 2>/dev/null)" >> "$LOG"
