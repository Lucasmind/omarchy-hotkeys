# Task: write README.md for this project

Audience: Rob, who uses this on his Omarchy desktop, likes large type and wants short plain sentences. Read DESIGN.md,
install/install.sh, install/*.lua, plugin/rob.hotkeys/*.qml and hotkeys/*.py first. Write only what the code does; do not invent
features. Plain Markdown, at most about 150 lines.

Sections, in this order:
1. What it is (two or three sentences).
2. Using it: hold Super (cheat sheet), add Shift (only Super+Shift keys, larger), red = clash, double-tap Super or click
   the bar icon (search), type a question, arrows + Enter (what Enter does for menu items, Omarchy shortcuts, app shortcuts),
   Esc. "Most used" and "×N" counts.
3. What it knows about: Omarchy/Hyprland binds, Omarchy menu, Herdr, tmux, Ghostty (read live), Chrome and Claude Code
   (curated lists in apps/, checked weekly).
4. Install / update: `./install/install.sh` (and `--extensa`), what it changes in ~/.config/hypr (list the files and lines), and
   that backups are made.
5. Troubleshooting: a table of symptom -> check. Include: search says Qwen is busy; nothing happens on double-tap; "Runtime
   error in lua" (lua-errors.log); shortcuts missing (rebuild keymap: `python3 -m hotkeys.collect` in ~/.local/share/rob-hotkeys,
   or curl -X POST 127.0.0.1:18111/reload); service status/logs (`systemctl --user status rob-hotkeys`,
   `journalctl --user -u rob-hotkeys`); usage report (`python3 -m hotkeys.usage`).
6. Files: where the keymap, combos list, usage log and error log live.
7. Development: tests (`python3 -m unittest discover -s tests`), services run a copy of HEAD so commit before install.

Done means README.md exists and every command in it was checked against the code (names, paths, flags). Say DONE.
