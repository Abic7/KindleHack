#!/bin/sh
# Main loop: sync every few hours, show the right frame each minute, suspend in between.
trap '' HUP
# shellcheck source=SCRIPTDIR/lib.sh
. /mnt/us/extensions/dashboard/bin/lib.sh
echo $$ > /tmp/dashboard.pid
log "loop pid $$"
lipc-set-prop com.lab126.powerd preventScreenSaver 1
sleep 4

# Suspending needs the Kindle's own UI stopped (it also hides the status bar).
# hidebar.txt = 0 keeps the UI running: no suspend, so the battery lasts much less.
HIDE=$(head -n 1 "$DIR/hidebar.txt" 2>/dev/null | tr -d '\r\n ')
SUSPEND=0; SUSFAIL=0
if [ "$HIDE" != "0" ]; then
  log "stopping framework (hides status bar, allows suspend)"
  /etc/init.d/framework stop >/dev/null 2>&1
  touch /tmp/dashboard.framework_stopped
  sleep 3
  if [ -w "$RTC" ]; then SUSPEND=1; else log "no RTC wake control at $RTC: staying awake"; fi
  # Save power while awake too; stop.sh puts the old governor back
  G=/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor
  if [ -w $G ]; then [ -f /tmp/dashboard.governor ] || cat $G > /tmp/dashboard.governor; echo powersave > $G; fi
  # Escape hatch: press Home to stop the dashboard and bring the Kindle UI back.
  # While suspended no key works, so press Power first: the dashboard then waits 30 s for Home.
  if command -v waitforkey >/dev/null 2>&1; then
    ( while true; do
        K=$(waitforkey 2>/dev/null)
        case "$K" in
          102|"102 "*) /bin/sh "$DIR/bin/stop.sh"; exit 0 ;;
        esac
        [ -n "$K" ] || sleep 2
      done ) &
    echo $! > /tmp/dashboard.keypid
  else
    log "waitforkey not found: hold power ~20s to restart if needed"
  fi
fi

# Sleep until the next minute (plus 1 s). Suspends to RAM when possible.
sleep_to_next_minute() {
  SECS=$(( 61 - $(now) % 60 ))
  if [ "$SUSPEND" = 1 ]; then
    T0=$(date +%s)
    # Arm the RTC alarm (clear any old one first) and never suspend without one armed
    [ "$(cat "$RTC" 2>/dev/null)" = "0" ] || printf '0' > "$RTC" 2>/dev/null
    printf '%s' "$SECS" > "$RTC" 2>/dev/null
    ARMED=$(cat "$RTC" 2>/dev/null)
    if [ -z "$ARMED" ] || [ "$ARMED" = "0" ]; then
      log "RTC alarm didn't arm: staying awake instead"; SUSPEND=0; sleep "$SECS"
    elif echo mem > /sys/power/state 2>/dev/null; then
      SLEPT=$(( $(date +%s) - T0 ))
      SUSFAIL=0
      if [ $SLEPT -lt $((SECS - 5)) ]; then   # woken early: someone pressed Power
        if [ -f /tmp/dashboard.keypid ]; then
          say "Press HOME within 30 s to exit the dashboard"
          sleep 30
        fi
        FORCE_FULL=1
      fi
    else
      # one failed suspend (busy, USB) is normal: just wait this minute out; give up after 3 in a row
      SUSFAIL=$((SUSFAIL + 1)); log "suspend failed ($SUSFAIL)"
      if [ $SUSFAIL -ge 3 ]; then log "suspend keeps failing: staying awake"; SUSPEND=0; fi
      sleep "$SECS"
    fi
  else
    sleep "$SECS"
  fi
}

# an interrupted frame swap leaves the old set in frames.old: put it back
[ -d "$CACHE/frames" ] || { [ -d "$CACHE/frames.old" ] && mv "$CACHE/frames.old" "$CACHE/frames"; }
load_state || NEXT_SYNC=0   # no usable state: sync now (and only then; failures wait RETRY)
FORCE_FULL=1
while true; do
  trim_log
  if [ -f /tmp/dashboard.syncnow ] || [ "$(now)" -ge "${NEXT_SYNC:-0}" ]; then
    rm -f /tmp/dashboard.syncnow
    if ! sync_frames radio_off; then
      # Keep ticking on the frames we have; try again in RETRY seconds,
      # or once the home Wi-Fi is back if it's switched off by then
      NEXT_SYNC=$(after_wifi_off $(( $(now) + ${RETRY:-900} )))
      log "next sync attempt in $(( (NEXT_SYNC - $(now)) / 60 )) min"
      [ -n "$START" ] || say "Dashboard: cannot reach the server ($(date +%H:%M)), retrying"
    fi
  fi
  draw_now
  sleep_to_next_minute
done
