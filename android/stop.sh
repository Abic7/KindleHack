#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/kindle-dashboard" || exit 1
if [ -f dash.pid ] && grep -q "dashboard.py" "/proc/$(cat dash.pid)/cmdline" 2>/dev/null; then
  kill "$(cat dash.pid)" && echo "Stopped."
else
  echo "Not running."
fi
rm -f dash.pid
termux-wake-unlock
