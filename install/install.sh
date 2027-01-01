#!/bin/bash
# Install or update the hotkeys helper on this machine. Safe to re-run. Undo with install/uninstall.sh.
#   install/install.sh                       plugin + daemon + Super-hold binds + bar icon
#   HOTKEYS_PORT=18112 install/install.sh    use another port (remembered for the next time)
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PLUG=$HOME/.config/omarchy/plugins/rob.hotkeys
UNITS=$HOME/.config/systemd/user
HYPR=$HOME/.config/hypr
SHELL_JSON=$HOME/.config/omarchy/shell.json
APP=$HOME/.local/share/rob-hotkeys

echo "== checks (nothing is changed yet)"
fail() { echo "STOP: $*" >&2; exit 1; }
for tool in omarchy omarchy-shell hyprctl git python3 systemctl curl; do
  command -v "$tool" >/dev/null || fail "'$tool' is missing. This needs Omarchy with shell plugins."
done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || fail "python3 is older than 3.10"
for file in hyprland.lua bindings.lua; do
  [ -f "$HYPR/$file" ] || fail "$HYPR/$file is missing. This needs an Omarchy release with Lua Hyprland config."
done
git -C "$ROOT" rev-parse -q --verify HEAD >/dev/null || fail "$ROOT is not a git clone"
[ -z "$(git -C "$ROOT" status --porcelain -- hotkeys apps)" ] ||
  echo "NOTE: hotkeys/ or apps/ has changes that are not committed. They will not be installed."
PORT=${HOTKEYS_PORT:-$(sed -n 's/^ExecStart=.*--port \([0-9]*\).*/\1/p' "$UNITS/rob-hotkeys.service" 2>/dev/null || true)}
PORT=${PORT:-18111}
[[ $PORT =~ ^[0-9]+$ ]] || fail "HOTKEYS_PORT must be a number"
if ! curl -s -m 2 "http://127.0.0.1:$PORT/health" | grep -q '"entries"'; then
  python3 - "$PORT" <<'PY' || fail "port $PORT is in use by another program. Pick another: HOTKEYS_PORT=18112 $0"
import socket, sys
with socket.socket() as s:
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try: s.bind(("127.0.0.1", int(sys.argv[1])))
    except (OSError, OverflowError): sys.exit(1)
PY
fi

# The service runs a copy of the last commit, not the working tree (an agent may be mid-edit there).
echo "== code (HEAD) -> $APP"
rm -rf "$APP.new" && mkdir -p "$APP.new"
git -C "$ROOT" archive HEAD hotkeys apps | tar -x -C "$APP.new"
rm -rf "$APP" && mv "$APP.new" "$APP"
mkdir -p "$HOME/.config/rob-hotkeys" "$HOME/.local/state/rob-hotkeys"

echo "== keymap"; (cd "$APP" && python3 -m hotkeys.collect)

echo "== plugin -> $PLUG"
mkdir -p "$PLUG/i18n"
cp "$ROOT"/plugin/rob.hotkeys/*.qml "$ROOT"/plugin/rob.hotkeys/*.js "$ROOT"/plugin/rob.hotkeys/manifest.json "$PLUG/"
cp "$ROOT"/plugin/rob.hotkeys/i18n/*.json "$PLUG/i18n/"
sed -i "s|127\.0\.0\.1:18111|127.0.0.1:$PORT|" "$PLUG/Api.js"
omarchy plugin validate "$PLUG"

echo "== daemon on port $PORT, and the weekly check of the hand-written keymaps"
mkdir -p "$UNITS"
sed "s|--port 18111|--port $PORT|" "$ROOT/install/rob-hotkeys.service" > "$UNITS/rob-hotkeys.service"
unit=$(<"$ROOT/install/rob-hotkeys-curated.service")
printf '%s\n' "${unit//@REPO@/"${ROOT//%/%%}"}" > "$UNITS/rob-hotkeys-curated.service"
cp "$ROOT/install/rob-hotkeys-curated.timer" "$UNITS/"
systemctl --user daemon-reload
systemctl --user enable rob-hotkeys.service
systemctl --user restart rob-hotkeys.service
systemctl --user enable --now rob-hotkeys-curated.timer

echo "== Hyprland"
cp "$ROOT/install/hypr-bindrecord.lua" "$HYPR/hotkeys-bindrecord.lua"
cp "$ROOT/install/hypr-usage.lua" "$HYPR/hotkeys-usage.lua"
python3 "$ROOT/install/hypr_config.py" add

echo "== bar"
if [ -f "$SHELL_JSON" ] && ! grep -q '"rob.hotkeys"' "$SHELL_JSON"; then
  backup="$SHELL_JSON.bak.$(date +%s)"; cp "$SHELL_JSON" "$backup"; echo "backup: $backup"
fi
omarchy bar put rob.hotkeys --section right ||
  echo "WARNING: the icon is not on the bar. Try: omarchy bar put rob.hotkeys --section right"
omarchy restart shell >/dev/null 2>&1 || echo "WARNING: could not restart the shell. Try: omarchy restart shell"

echo "== check"
for _ in $(seq 20); do curl -s -m 1 "http://127.0.0.1:$PORT/health" && break; sleep 0.5; done || true
echo
[ "$(hyprctl repl 'return type(rob_hotkeys.super_press)' 2>/dev/null)" = function ] ||
  echo "WARNING: Hyprland did not load hotkeys-usage.lua, so Shift and the double tap will not work."
systemctl --user is-active -q rob-hotkeys.service || fail "the daemon is not running: journalctl --user -u rob-hotkeys"
echo "done. Hold Super for the cheat sheet, double-tap it to search, right-click the bar icon for settings."
