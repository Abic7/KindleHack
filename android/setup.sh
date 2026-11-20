#!/data/data/com.termux/files/usr/bin/bash
# One-time setup for the dashboard renderer on Android (Termux).
# Run from anywhere inside a copy of this repository:   bash android/setup.sh
set -e
REPO="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$HOME/kindle-dashboard"

echo "== Installing Python and libraries (takes a few minutes the first time) =="
pkg update -y
pkg install -y python python-pillow
# Pillow comes from Termux's package above (no compiler needed); pip installs the rest, pinned.
grep -vi '^pillow' "$REPO/renderer/requirements.txt" > "$PREFIX/tmp/dash-reqs.txt"
pip install -r "$PREFIX/tmp/dash-reqs.txt"

echo "== Copying renderer to $DEST =="
mkdir -p "$DEST/fonts"
cp "$REPO/renderer/dashboard.py" "$REPO/renderer/quotes.txt" "$DEST/"
cp "$REPO/renderer/fonts/"* "$DEST/fonts/"
cp "$REPO/android/start.sh" "$REPO/android/stop.sh" "$DEST/"
chmod +x "$DEST/start.sh" "$DEST/stop.sh"
if [ ! -f "$DEST/config.json" ]; then
  cp "$REPO/renderer/config.example.json" "$DEST/config.json"
  chmod 600 "$DEST/config.json"
  echo "!! Created $DEST/config.json from the example. Edit it (calendar URL, cities) before starting."
fi

echo "== Auto-start on boot (needs the Termux:Boot app, opened once) =="
mkdir -p "$HOME/.termux/boot"
cp "$REPO/android/boot-dashboard.sh" "$HOME/.termux/boot/start-dashboard"
chmod +x "$HOME/.termux/boot/start-dashboard"

echo
echo "Setup done. Start it with:   ~/kindle-dashboard/start.sh"
