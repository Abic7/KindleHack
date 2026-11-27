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
# tick.txt = minutes between clock updates (1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30 or 60).
# Fewer updates = less time awake = a much longer battery life. Anything else means 1.
TICK=$(head -n 1 "$DIR/tick.txt" 2>/dev/null | tr -cd '0-9')
case "$TICK" in ""|0|*[!0-9]*) TICK=1 ;; esac
[ $((60 % TICK)) -eq 0 ] 2>/dev/null || TICK=1
log "clock updates every $TICK min"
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
  # wake at the next multiple of TICK minutes (TICK=1: every minute), 1 s past the minute
  # (never more often than the frames change: STEP minutes apart)
  T=$TICK; [ "${STEP:-1}" -gt "$T" ] && T=$STEP
  NOW=$(now); SECS=$(( ( NOW / 60 / T + 1 ) * T * 60 + 1 - NOW ))
  if [ "$SUSPEND" = 1 ]; then
    T0=$(date +%s)
    # Arm the RTC alarm (clear any old one first) and never suspend without one armed
    [ "$(cat "$RTC" 2>/dev/null)" = "0" ] || printf '0' > "$RTC" 2>/dev/null
    printf '%s' "$SECS" > "$RTC" 2>/dev/null
    ARMED=$(cat "$RTC" 2>/dev/null)
    if [ -z "$ARMED" ] || [ "$ARMED" = "0" ]; then
      log "RTC alarm didn't arm: staying awake instead"; SUSPEND=0; sleep "$SECS"
    elif SUSERR=$( { echo mem > /sys/power/state; } 2>&1 ); then   # exit status only; the text is for the log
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
      SUSFAIL=$((SUSFAIL + 1)); log "suspend failed ($SUSFAIL): $(echo "$SUSERR" | tr '\n' ' ' | cut -c1-120)"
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
    if sync_frames radio_off; then
      SYNCFAILS=0
    else
      # Keep ticking on the frames we have. Wait longer after each failure in a row
      # (each try keeps the Wi-Fi radio on for minutes), or until the home Wi-Fi is back.
      SYNCFAILS=$(( ${SYNCFAILS:-0} + 1 ))
      if [ $SYNCFAILS -ge 4 ]; then MULT=4; elif [ $SYNCFAILS -ge 2 ]; then MULT=2; else MULT=1; fi
      NEXT_SYNC=$(after_wifi_off $(( $(now) + ${RETRY:-900} * MULT )))
      log "next sync attempt in $(( (NEXT_SYNC - $(now)) / 60 )) min"
      [ -n "$START" ] || say "Dashboard: cannot reach the server ($(date +%H:%M)), retrying"
    fi
  fi
  draw_now
  sleep_to_next_minute
done
