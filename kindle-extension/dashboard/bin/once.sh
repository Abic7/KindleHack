#!/bin/sh
# "Sync now": if the dashboard is running, ask it to sync at its next wake-up.
# Otherwise download fresh frames once (leaving Wi-Fi on) and show the current minute.
sleep 2
# shellcheck source=SCRIPTDIR/lib.sh
. /mnt/us/extensions/dashboard/bin/lib.sh
if [ -f /tmp/dashboard.pid ] && kill -0 "$(cat /tmp/dashboard.pid)" 2>/dev/null; then
  touch /tmp/dashboard.syncnow
  say "Dashboard will sync within a minute"
  exit 0
fi
load_state
FORCE_FULL=1
if sync_frames keep_wifi; then draw_now; else say "Dashboard: cannot reach the server ($(date +%H:%M))"; fi
