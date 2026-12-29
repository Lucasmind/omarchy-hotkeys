#!/bin/bash
# Install or update the hotkeys helper on this machine. Safe to re-run.
#   install/install.sh            plugin + daemon unit + Super-hold binds + bar widget
# (The original had an --extensa option that set up the build machine's own model server as a
#  login service. That part was machine-specific and is left out; run your model server yourself.)
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PLUG=$HOME/.config/omarchy/plugins/rob.hotkeys
UNITS=$HOME/.config/systemd/user
BIND=$HOME/.config/hypr/bindings.lua

# The services run a copy of the last commit, not the working tree (a subagent may be mid-edit there).
APP=$HOME/.local/share/rob-hotkeys
echo "== code (HEAD) -> $APP"
rm -rf "$APP.new" && mkdir -p "$APP.new"
git -C "$ROOT" archive HEAD hotkeys apps | tar -x -C "$APP.new"
rm -rf "$APP" && mv "$APP.new" "$APP"

echo "== keymap"; (cd "$APP" && python3 -m hotkeys.collect)

echo "== plugin -> $PLUG"
mkdir -p "$PLUG/i18n"
cp "$ROOT"/plugin/rob.hotkeys/*.qml "$ROOT"/plugin/rob.hotkeys/*.js "$ROOT"/plugin/rob.hotkeys/manifest.json "$PLUG/"
cp "$ROOT"/plugin/rob.hotkeys/i18n/*.json "$PLUG/i18n/"
omarchy plugin validate "$PLUG"

echo "== daemon unit"
mkdir -p "$UNITS"
cp "$ROOT/install/rob-hotkeys.service" "$UNITS/"
systemctl --user daemon-reload
systemctl --user enable rob-hotkeys.service
systemctl --user restart rob-hotkeys.service

echo "== bind recorder (Enter runs a shortcut from the search)"
cp "$ROOT/install/hypr-bindrecord.lua" "$HOME/.config/hypr/hotkeys-bindrecord.lua"
if ! grep -q hotkeys-bindrecord "$HOME/.config/hypr/hyprland.lua"; then
  cp "$HOME/.config/hypr/hyprland.lua" "$HOME/.config/hypr/hyprland.lua.bak.$(date +%s)"
  sed -i 's|^require("default.hypr.omarchy")|-- rob.hotkeys: record what each bind does (pass-through; see the file)\npcall(dofile, os.getenv("HOME") .. "/.config/hypr/hotkeys-bindrecord.lua")\n\n&|' "$HOME/.config/hypr/hyprland.lua"
fi
echo "== Super-hold binds"
if ! grep -q "rob.hotkeys: hold Super for the cheat sheet" "$BIND"; then
  cp "$BIND" "$BIND.bak.$(date +%s)"
  { echo; cat "$ROOT/install/hypr-bindings.lua"; } >> "$BIND"
  hyprctl reload >/dev/null
fi
echo "== usage counter (phase 4)"
cp "$ROOT/install/hypr-usage.lua" "$HOME/.config/hypr/hotkeys-usage.lua"
if ! grep -q "hotkeys-usage.lua" "$BIND"; then
  cp "$BIND" "$BIND.bak.$(date +%s)"
  printf '%s\n' '' '-- rob.hotkeys: count which shortcuts get used (only known shortcuts are ever written; see the file)' \
    'dofile(os.getenv("HOME") .. "/.config/hypr/hotkeys-usage.lua")' >> "$BIND"
fi
hyprctl reload >/dev/null
hyprctl configerrors

if [ -f "$ROOT/install/rob-hotkeys-curated.timer" ]; then
  echo "== weekly check of the hand-written keymaps"
  cp "$ROOT/install/rob-hotkeys-curated.service" "$ROOT/install/rob-hotkeys-curated.timer" "$UNITS/"
  systemctl --user daemon-reload
  systemctl --user enable --now rob-hotkeys-curated.timer
fi

echo "== bar"
omarchy bar put rob.hotkeys --section right 2>/dev/null || echo "(already on the bar, or put it there with: omarchy bar put rob.hotkeys --section right)"
omarchy restart shell >/dev/null 2>&1 && echo "shell restarted (sibling QML files are cached until then)"
echo done
