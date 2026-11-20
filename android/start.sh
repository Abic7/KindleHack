#!/data/data/com.termux/files/usr/bin/bash
# Start the dashboard in the background and keep the tablet from sleeping it.
cd "$HOME/kindle-dashboard" || exit 1
termux-wake-lock
running() {  # true only if dash.pid points at OUR dashboard.py (a stale PID can be reused after reboot)
  [ -f dash.pid ] && grep -q "dashboard.py" "/proc/$(cat dash.pid)/cmdline" 2>/dev/null
}
if running; then
  echo "Already running (pid $(cat dash.pid))."
else
  nohup python -u dashboard.py > dash.log 2>&1 &
  echo $! > dash.pid
  for _ in $(seq 1 30); do grep -q "Kindle URL" dash.log && break; sleep 1; done
fi
grep -m1 "Kindle URL" dash.log || tail -n 20 dash.log
