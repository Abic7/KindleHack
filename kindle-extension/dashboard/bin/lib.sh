#!/bin/sh
# shellcheck disable=SC2034  # variables are used by the scripts that source this file
# Shared functions for loop.sh and once.sh (sourced, not run directly).
#
# Battery-saving design:
#  - Wi-Fi is on only while syncing (every few hours; the server decides when).
#  - Each sync downloads one full-screen frame per minute until the next sync.
#  - Between minutes the Kindle suspends to RAM with an RTC wake alarm, wakes,
#    draws the frame for the current minute, and suspends again.
DIR=/mnt/us/extensions/dashboard
CACHE=$DIR/cache
STATE=$CACHE/frames/state.txt   # inside frames/: the rename that swaps frames also swaps the state
LOG=$DIR/dashboard.log
RTC=/sys/devices/platform/mxc_rtc.0/wakeup_enable

log() { echo "$(date '+%m-%d %H:%M:%S') $*" >> "$LOG"; }

trim_log() {  # keep the log on the USB drive small
  if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 200000 ]; then
    tail -n 300 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
  fi
}

say() { eips 1 38 "$1                                        " >/dev/null 2>&1; }

server_base() {  # accepts http://host:8765 or the old http://host:8765/dash.png
  head -n 1 "$DIR/server.txt" 2>/dev/null | tr -d '\r\n ' | sed 's#/dash\.png$##; s#/$##'
}

num() {  # read a digits-only value from a key=value file; never executes the file
  sed -n "s/^$1=\([0-9]\{1,10\}\)$/\1/p" "$2" | head -n 1
}

battery() { tmo 5 gasgauge-info -c 2>/dev/null | tr -dc '0-9'; }

# tmo SECONDS command...: run a command but give up (and kill it) after SECONDS.
# Kindle system commands can hang forever, which would freeze the whole dashboard.
tmo() {
  T=$1; shift
  "$@" &
  P=$!
  I=0
  while kill -0 "$P" 2>/dev/null; do
    if [ $I -ge "$T" ]; then
      kill "$P" 2>/dev/null; sleep 1; kill -9 "$P" 2>/dev/null
      log "timeout after ${T}s: $*"; return 124   # give up on it even if the kernel will not let it die
    fi
    sleep 1; I=$((I + 1))
  done
  wait "$P"
}

# If the server's address changed (the tablet got a new DHCP address), find it again:
# ask every address on the Kindle's own /24 for /kindle/ping, 24 at a time, 3 s each.
probe_host() {  # $1 ip  $2 port  $3 output file; no logging
  wget -q -O "$3" "http://$1:$2/kindle/ping" 2>/dev/null &
  p=$!
  ( sleep 3; kill "$p" 2>/dev/null ) &
  w=$!
  wait "$p"; kill "$w" 2>/dev/null
}

discover_server() {  # on success sets BASE and rewrites server.txt
  MY=$(tmo 5 ifconfig wlan0 2>/dev/null | sed -n 's/.*inet addr:\([0-9]\{1,3\}\.[0-9]\{1,3\}\.[0-9]\{1,3\}\)\.[0-9]\{1,3\}.*/\1/p' | head -n 1)
  PORT=${BASE##*:}
  case $PORT in ''|*[!0-9]*) return 1 ;; esac
  [ -n "$MY" ] || return 1
  log "discover: server not at $BASE, looking on $MY.0/24"
  say "Dashboard: looking for the server ($(date +%H:%M))"
  PD=/tmp/dash_probe; rm -rf "$PD"; mkdir -p "$PD"
  a=1; HIT=
  while [ $a -le 254 ] && [ -z "$HIT" ]; do
    n=0
    while [ $n -lt 24 ] && [ $a -le 254 ]; do
      probe_host "$MY.$a" "$PORT" "$PD/$a" &
      a=$((a + 1)); n=$((n + 1))
    done
    wait
    HIT=$(grep -l '^kindle-dashboard$' "$PD"/* 2>/dev/null | head -n 1)
  done
  [ -n "$HIT" ] || { log "discover: no server found"; rm -rf "$PD"; return 1; }
  NEWBASE="http://$MY.${HIT##*/}:$PORT"
  rm -rf "$PD"
  echo "$NEWBASE" > "$DIR/server.txt.new" && mv "$DIR/server.txt.new" "$DIR/server.txt" \
    || log "discover: could not save server.txt"
  BASE=$NEWBASE
  log "discover: found server at $BASE"
  return 0
}

wifi_on()  { tmo 15 lipc-set-prop com.lab126.cmd wirelessEnable 1 >/dev/null 2>&1 || log "wifi_on: lipc failed or timed out"; }
wifi_off() { tmo 15 lipc-set-prop com.lab126.cmd wirelessEnable 0 >/dev/null 2>&1 || log "wifi_off: lipc failed or timed out"; }

wifi_state() {  # one-line summary for the log
  { tmo 5 wpa_cli -i wlan0 status 2>/dev/null | grep -e wpa_state -e '^ssid'; tmo 5 iwconfig wlan0 2>/dev/null | grep -e Signal -e "Power Management" -e Missed; } | tr -s ' \n' ' '
}

wifi_up() {  # associated with an access point and has an IP address
  tmo 5 wpa_cli -i wlan0 status 2>/dev/null | grep -q 'wpa_state=COMPLETED' \
    && tmo 5 ifconfig wlan0 2>/dev/null | grep -q 'inet addr'
}

# The Kindle keeps its saved networks switched off in wpa_supplicant and only joins one when asked.
# Switching the radio on is not enough, so ask the way the Kindle's own Wi-Fi screen does.
wifi_enable_all() {
  for id in $(tmo 5 wpa_cli -i wlan0 list_networks 2>/dev/null | sed -n 's/^\([0-9]\{1,3\}\)[^0-9].*/\1/p'); do
    tmo 5 wpa_cli -i wlan0 enable_network "$id" >/dev/null 2>&1
  done
  tmo 5 wpa_cli -i wlan0 reconnect >/dev/null 2>&1
}
wifi_ask() { tmo 10 lipc-set-prop com.lab126.cmd ensureConnection wifi >/dev/null 2>&1; }

# Make sure the Wi-Fi really joins a saved network before syncing (waits up to ~2 minutes,
# nudging wpa_supplicant to reconnect). Returns non-zero if it never joined.
wifi_ensure() {
  log "wifi: checking ($(wifi_state))"
  type wpa_cli >/dev/null 2>&1 || return 0   # no wpa_cli (not a Kindle): nothing to check
  n=0; END=$(( $(date +%s) + 120 ))
  while [ "$(date +%s)" -lt "$END" ]; do
    # the chip's power saving makes it miss the router's beacons and drop off: keep it off while we sync
    tmo 5 iwconfig wlan0 power off >/dev/null 2>&1
    # power saving can come back when the link comes up: switch it off again before downloading
    wifi_up && { tmo 5 iwconfig wlan0 power off >/dev/null 2>&1; log "wifi: joined ($(wifi_state))"; return 0; }
    # not joined yet: ask the Kindle to connect (step 2), enable the saved networks (step 5), then keep asking
    if [ $n -eq 2 ]; then log "wifi: asking the Kindle to connect"; wifi_ask
    elif [ $n -eq 5 ]; then log "wifi: enabling saved networks"; wifi_enable_all
    elif [ $n -gt 5 ] && [ $((n % 8)) -eq 0 ]; then wifi_ask; wifi_enable_all; fi
    sleep 3; n=$((n + 1))
  done
  log "wifi: did not join a network: $(wifi_state) networks: $(tmo 5 wpa_cli -i wlan0 list_networks 2>/dev/null | tr '\n\t' ';;')"
  log "wifi: in range: $(tmo 5 wpa_cli -i wlan0 scan_results 2>/dev/null | sed -n '2,9p' | cut -f3,5 | tr '\n\t' ';,')"
  return 1
}

load_state() {  # sets OFFSET START FRAMES NEXT_SYNC RETRY FULLMIN (empty if never synced)
  OFFSET=0; START=; FRAMES=; NEXT_SYNC=0; RETRY=900; FULLMIN=60; STEP=1
  [ -f "$STATE" ] || return 1
  START=$(num start "$STATE"); FRAMES=$(num frames "$STATE"); NEXT_SYNC=$(num next_sync "$STATE")
  RETRY=$(num retry "$STATE"); FULLMIN=$(num fullmin "$STATE"); AFTERWIFI=$(num afterwifi "$STATE")
  OFFSET=$(sed -n 's/^offset=\(-\{0,1\}[0-9]\{1,10\}\)$/\1/p' "$STATE" | head -n 1)
  [ -n "$OFFSET" ] || OFFSET=0
  STEP=$(num step "$STATE")   # minutes between frames (the server sends fewer frames when it draws no clock)
  case "$STEP" in ""|0) STEP=1 ;; esac
  [ "$STEP" -le 60 ] && [ $((60 % STEP)) -eq 0 ] || STEP=1
  [ -n "$RETRY" ] || RETRY=900
  [ -n "$FULLMIN" ] || FULLMIN=60
  [ -n "$START" ] && [ -n "$FRAMES" ] && [ -n "$NEXT_SYNC" ]
}

now() { echo $(( $(date +%s) + OFFSET )); }   # server-corrected time

# after_wifi_off TIME: TIME, or AFTERWIFI seconds after the home Wi-Fi comes back if TIME falls in
# one of the off periods (or the router's boot time after them) the server listed (quiet=start-end
# lines; digits only).
after_wifi_off() {
  T=$1
  # shellcheck disable=SC2013  # values are digits-only, so word splitting is safe
  for W in $(sed -n 's/^quiet=\([0-9]\{1,10\}\)-\([0-9]\{1,10\}\)$/\1-\2/p' "$STATE" 2>/dev/null); do
    S=${W%-*}; E=${W#*-}
    if [ "$T" -ge "$S" ] && [ "$T" -lt $((E + ${AFTERWIFI:-1800})) ]; then T=$((E + ${AFTERWIFI:-1800})); fi
  done
  echo "$T"
}

# sync [keep_wifi]: download a new set of frames. Returns non-zero on failure.
sync_frames() {
  BASE=$(server_base)
  if [ -z "$BASE" ]; then
    say "Dashboard: copy server.example.txt to server.txt and set your server address"
    log "no server.txt"; return 1
  fi
  say "Dashboard: connecting to Wi-Fi, please wait ($(date +%H:%M))"
  log "sync: start"
  wifi_on
  log "sync: radio on"
  wifi_ensure
  B=$(battery)
  mkdir -p "$CACHE"
  rm -f /tmp/dash_manifest.txt
  ok=0; i=0; disc=0
  while [ $i -lt 20 ]; do  # Wi-Fi takes a while to reconnect: try for about a minute
    if tmo 30 wget -q -O /tmp/dash_manifest.txt "$BASE/kindle/manifest.txt?batt=$B" 2>/dev/null \
       && [ -s /tmp/dash_manifest.txt ]; then ok=1; break; fi
    # after a few misses, look for the server on the network (once per sync)
    if [ $i -eq 4 ] && [ $disc -eq 0 ]; then disc=1; discover_server; fi
    sleep 3; i=$((i + 1))
  done
  T_LOCAL=$(date +%s)
  if [ $ok -ne 1 ]; then
    log "sync: cannot reach $BASE ($(wifi_state))"; [ "$1" = keep_wifi ] || wifi_off; return 1
  fi
  M=/tmp/dash_manifest.txt
  ID=$(num id $M); SE=$(num server_epoch $M); ST=$(num start_minute $M); FR=$(num frames $M)
  NS=$(num next_sync $M); RT=$(num retry_sec $M); FM=$(num full_refresh_min $M); AW=$(num after_wifi_sec $M)
  SP=$(num frame_step $M); case "$SP" in ""|0) SP=1 ;; esac
  { [ "$SP" -le 60 ] && [ $((60 % SP)) -eq 0 ]; } || SP=1
  if [ -z "$ID" ] || [ -z "$SE" ] || [ -z "$ST" ] || [ -z "$FR" ] || [ -z "$NS" ]; then
    log "sync: bad manifest"; [ "$1" = keep_wifi ] || wifi_off; return 1
  fi
  # Sanity limits: a nonsense manifest must not freeze or hammer the Kindle.
  if [ "$FR" -lt 1 ] || [ "$FR" -gt 5000 ] || [ "$SE" -lt 1700000000 ] || [ "$SE" -gt 2100000000 ]; then
    log "sync: manifest values out of range"; [ "$1" = keep_wifi ] || wifi_off; return 1
  fi
  [ "$NS" -lt $((SE + 300)) ] && NS=$((SE + 300))
  [ "$NS" -gt $((SE + 90000)) ] && NS=$((SE + 90000))
  # Download in small parts (each size-checked, retried 4 times): one big file
  # is easily cut short by the Kindle's slow Wi-Fi.
  rm -rf "$CACHE/frames.new"; mkdir -p "$CACHE/frames.new"
  PARTS=$(sed -n 's/^part=\([0-9]\{1,6\}\)-\([0-9]\{1,9\}\)$/\1-\2/p' "$M")
  [ -n "$PARTS" ] || { log "sync: manifest lists no parts"; rm -rf "$CACHE/frames.new"; [ "$1" = keep_wifi ] || wifi_off; return 1; }
  say "Dashboard: downloading, please wait ($(date +%H:%M))"
  for PT in $PARTS; do
    K=${PT%-*}; SZ=${PT#*-}; got=0; tries=0; WHY=
    while [ $tries -lt 4 ]; do
      rm -f "$CACHE/part.tar" "$CACHE/part.err"
      if tmo 90 wget -q -O "$CACHE/part.tar" "$BASE/kindle/frames.tar?id=$ID&p=$K" 2>"$CACHE/part.err"; then
        GOT=$(wc -c < "$CACHE/part.tar" 2>/dev/null)
        if [ "${GOT:-0}" -ne "$SZ" ]; then WHY="got ${GOT:-0} of $SZ bytes"
        elif tar -xf "$CACHE/part.tar" -C "$CACHE/frames.new" 2>>"$LOG"; then got=1; break
        else WHY="could not unpack"; fi
      else
        R=$?; WHY="download error (exit $R): $(head -n 1 "$CACHE/part.err" 2>/dev/null | cut -c1-90)"
      fi
      tries=$((tries + 1)); sleep 4
    done
    rm -f "$CACHE/part.tar" "$CACHE/part.err"
    if [ $got -ne 1 ]; then
      log "sync: part $K failed after $tries tries ($WHY; $(wifi_state))"; rm -rf "$CACHE/frames.new"
      [ "$1" = keep_wifi ] || wifi_off; return 1
    fi
  done
  [ "$1" = keep_wifi ] || wifi_off   # done with the network: radio off
  [ -s "$CACHE/frames.new/f0000.png" ] || { log "sync: no first frame"; rm -rf "$CACHE/frames.new"; return 1; }
  {
    echo "start=$ST"; echo "frames=$FR"; echo "step=$SP"; echo "next_sync=$NS"
    echo "offset=$((SE - T_LOCAL))"; echo "retry=${RT:-900}"; echo "fullmin=${FM:-60}"; echo "afterwifi=${AW:-1800}"
    grep '^quiet=[0-9]\{1,10\}-[0-9]\{1,10\}$' "$M" || true   # no wifi_off rules is fine
  } > "$CACHE/frames.new/state.txt" || { log "sync: cannot write state"; rm -rf "$CACHE/frames.new"; return 1; }
  # Swap in the new frames (state.txt travels inside), keeping the old set until the swap is done
  rm -rf "$CACHE/frames.old"; [ -d "$CACHE/frames" ] && mv "$CACHE/frames" "$CACHE/frames.old"
  mv "$CACHE/frames.new" "$CACHE/frames" || { log "sync: swap failed"; [ -d "$CACHE/frames.old" ] && mv "$CACHE/frames.old" "$CACHE/frames"; return 1; }
  rm -rf "$CACHE/frames.old"
  load_state || { log "sync: state unreadable"; return 1; }
  log "sync ok: $FR frames, battery ${B:-?}%, clock offset ${OFFSET}s, next sync in $(( (NS - $(now)) / 60 )) min"
  FORCE_FULL=1
  return 0
}

# Draw the frame for the current minute. Full (flashing) refresh after a sync,
# on the hour (or every FULLMIN minutes) to clear ghosting; otherwise a partial update,
# which only changes the pixels that differ (the clock digits).
draw_now() {
  [ -n "$START" ] || return 1
  N=$(now); IDX=$(( (N / 60 - START) / STEP ))
  [ $IDX -lt 0 ] && IDX=0
  if [ $IDX -ge "$FRAMES" ]; then IDX=$((FRAMES - 1)); STALE_CLOCK=1; else STALE_CLOCK=0; fi
  F=$(printf '%s/frames/f%04d.png' "$CACHE" "$IDX")
  [ -f "$F" ] || { log "missing $F"; NEXT_SYNC=0; return 1; }
  if [ "${FORCE_FULL:-0}" = 1 ] || { [ "$FULLMIN" -gt 0 ] && [ $(( (N / 60) % FULLMIN )) -eq 0 ]; }; then
    eips -c >/dev/null 2>&1; eips -f -g "$F" >/dev/null 2>&1
    sleep 4   # let the e-ink finish its flashing refresh before the Kindle can go to sleep
  else
    eips -g "$F" >/dev/null 2>&1
    sleep 2   # same for a normal update: suspending mid-refresh leaves a garbled, washed-out screen
  fi
  FORCE_FULL=0
  [ "$STALE_CLOCK" = 1 ] && say "Clock stopped: cannot reach the server since last sync"
  return 0
}
