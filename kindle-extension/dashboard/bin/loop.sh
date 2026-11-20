#!/bin/sh
trap '' HUP
DIR=/mnt/us/extensions/dashboard
INTERVAL=$(head -n 1 "$DIR/interval.txt" 2>/dev/null | tr -d '\r\n ')
case "$INTERVAL" in ''|*[!0-9]*) INTERVAL=300 ;; esac   # not a number -> default
[ "$INTERVAL" -lt 30 ] && INTERVAL=30                       # never hammer the server
echo $$ > /tmp/dashboard.pid
echo "loop pid $$ interval $INTERVAL"
lipc-set-prop com.lab126.powerd preventScreenSaver 1
sleep 4

# Hide the Kindle's own UI (status bar) unless hidebar.txt says 0
HIDE=$(head -n 1 "$DIR/hidebar.txt" 2>/dev/null | tr -d '\r\n ')
if [ "$HIDE" != "0" ]; then
  echo "stopping framework to hide status bar"
  /etc/init.d/framework stop >/dev/null 2>&1
  touch /tmp/dashboard.framework_stopped
  sleep 3
  # Escape hatch: press Home to stop the dashboard and bring the Kindle UI back
  if command -v waitforkey >/dev/null 2>&1; then
    ( while true; do
        K=$(waitforkey 2>/dev/null)
        echo "key: $K"
        case "$K" in
          102|"102 "*) /bin/sh "$DIR/bin/stop.sh"; exit 0 ;;
        esac
      done ) &
    echo $! > /tmp/dashboard.keypid
    echo "home-key watcher on (pid $!)"
  else
    echo "waitforkey not found: hold power ~20s to restart if needed"
  fi
fi

while true; do
  if . "$DIR/bin/fetch.sh"; then echo "$(date +%H:%M) ok"; else echo "$(date +%H:%M) fetch failed"; fi
  sleep "$INTERVAL"
done
