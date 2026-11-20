#!/bin/sh
# Fetch the dashboard image and draw it full-screen. Returns non-zero on failure.
# Sourced by loop.sh/once.sh, so "return" is used; "|| exit" covers direct execution.
# shellcheck disable=SC2317
DIR=/mnt/us/extensions/dashboard
if [ ! -f "$DIR/server.txt" ]; then
  eips 1 38 "Dashboard: copy server.example.txt to server.txt and set your server address"
  return 1 2>/dev/null || exit 1
fi
URL=$(head -n 1 "$DIR/server.txt" | tr -d '\r\n ')
rm -f /tmp/dash_new.png
if wget -q -O /tmp/dash_new.png "$URL" && [ -s /tmp/dash_new.png ]; then
  mv /tmp/dash_new.png /tmp/dash.png
  eips -c
  eips -g /tmp/dash.png
  return 0 2>/dev/null || exit 0
else
  eips 1 38 "Dashboard: can't reach the server ($(date +%H:%M))   "
  return 1 2>/dev/null || exit 1
fi
