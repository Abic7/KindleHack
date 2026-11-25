#!/bin/sh
DIR=/mnt/us/extensions/dashboard
LOG=$DIR/dashboard.log
if [ -f /tmp/dashboard.pid ]; then kill "$(cat /tmp/dashboard.pid)" 2>/dev/null; rm -f /tmp/dashboard.pid; fi
if [ -f /tmp/dashboard.keypid ]; then kill "$(cat /tmp/dashboard.keypid)" 2>/dev/null; rm -f /tmp/dashboard.keypid; fi
killall waitforkey 2>/dev/null
{ printf 0 > /sys/devices/platform/mxc_rtc.0/wakeup_enable; } 2>/dev/null   # disarm the wake alarm
G=/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor
if [ -f /tmp/dashboard.governor ]; then cat /tmp/dashboard.governor > $G 2>/dev/null; rm -f /tmp/dashboard.governor; fi
rm -f /tmp/dashboard.syncnow
echo "=== stopped $(date) ===" >> "$LOG"
eips -c
if [ -f /tmp/dashboard.framework_stopped ]; then
  rm -f /tmp/dashboard.framework_stopped
  eips 1 38 "Restarting Kindle screen, please wait..."
  /etc/init.d/framework start >> "$LOG" 2>&1
fi
# lipc can hang, so these run in the background and cannot hold up the restart
( lipc-set-prop com.lab126.powerd preventScreenSaver 0 2>/dev/null
  lipc-set-prop com.lab126.cmd wirelessEnable 1 >/dev/null 2>&1 ) &
