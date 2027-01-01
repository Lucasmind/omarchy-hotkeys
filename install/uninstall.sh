#!/bin/bash
# Take the hotkeys helper off this machine. Needs no sudo. Safe to re-run.
#   install/uninstall.sh            keeps your settings and the usage log
#   install/uninstall.sh --purge    deletes those too
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
UNITS=$HOME/.config/systemd/user
SHELL_JSON=$HOME/.config/omarchy/shell.json
PURGE=
case "${1:-}" in
  "") ;;
  --purge) PURGE=1 ;;
  *) sed -n '2,4s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac

echo "== Hyprland"
# First, so nothing calls the plugin once it is gone. Stops here if Hyprland rejects the change.
python3 "$ROOT/install/hypr_config.py" remove
rm -f "$HOME/.config/hypr/hotkeys-bindrecord.lua" "$HOME/.config/hypr/hotkeys-usage.lua"
# The binds are gone from the files, but the wrapped bind function stays until the next reload.
hyprctl reload >/dev/null || true

echo "== services"
systemctl --user disable --now rob-hotkeys.service rob-hotkeys-curated.timer 2>/dev/null || true
rm -f "$UNITS/rob-hotkeys.service" "$UNITS/rob-hotkeys-curated.service" "$UNITS/rob-hotkeys-curated.timer"
rm -f "$HOME/.local/share/systemd/timers/stamp-rob-hotkeys-curated.timer"
systemctl --user daemon-reload

echo "== bar icon and plugin"
if [ -f "$SHELL_JSON" ] && grep -q '"rob.hotkeys"' "$SHELL_JSON"; then
  backup="$SHELL_JSON.bak.$(date +%s)"; cp "$SHELL_JSON" "$backup"; echo "backup: $backup"
  omarchy plugin disable rob.hotkeys || true
fi
rm -rf "$HOME/.config/omarchy/plugins/rob.hotkeys"
if grep -q '"rob.hotkeys"' "$SHELL_JSON" 2>/dev/null; then
  echo "NOTE: rob.hotkeys is still named in $SHELL_JSON. Remove that entry by hand."
fi
omarchy restart shell >/dev/null 2>&1 || true

rm -rf "$HOME/.local/share/rob-hotkeys" "$HOME/.cache/rob-hotkeys"
if [ -n "$PURGE" ]; then
  rm -rf "$HOME/.config/rob-hotkeys" "$HOME/.local/state/rob-hotkeys"
  echo "settings and usage log deleted"
else
  echo "kept: ~/.config/rob-hotkeys (settings) and ~/.local/state/rob-hotkeys (usage log)"
fi
echo "done. Backups of the files it edited are next to them, named .bak.<time>."
