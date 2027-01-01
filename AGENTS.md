# Installing the hotkeys helper: instructions for a coding agent

You are helping a person install this tool on their own Omarchy machine. Work through the steps in order.
Do not change anything until step 3, and only after the person says yes.

## 1. Check the requirements

Run these and report what you find. Stop and tell the person if any of them fail.

- `hyprctl version` works, and `~/.config/hypr/hyprland.lua` and `~/.config/hypr/bindings.lua` exist.
  This tool needs an Omarchy release with Lua Hyprland config and shell plugins. If those files are
  `.conf` files instead, stop: this version of the tool will not work there.
- `grep -n 'require("default.hypr.omarchy")' ~/.config/hypr/hyprland.lua` finds a line.
  The installer puts one line just before it. If it is missing, tell the person that pressing Enter on a
  shortcut in the search will not work, and ask whether to go on.
- The `omarchy` command exists. The installer uses `omarchy plugin validate`, `omarchy bar put`,
  `omarchy restart shell` and `omarchy menu herdr|tmux keybindings --print`. Check the plugin directory
  `~/.config/omarchy/plugins` exists or can be made.
- `python3 --version` is 3.10 or newer. No Python packages are needed.
- `git`, `systemctl --user` and `notify-send` are available.
- This folder is a git clone (`git rev-parse HEAD` works). The installer copies the last commit, not
  the working tree, so commit any local edits first.

## 2. Ask about the local model, and read what will change

The search works without a model, with plain word matching. With one it also understands loose questions. Ask the
person whether they run a local model, and which. Do not assume.

- The daemon looks for one by itself when the search opens: a running Omarchy local model, Ollama (11434), LM Studio
  (1234), then an OpenAI-compatible server on 8080, 8000 or 18101. It only tries this machine and skips Ollama's cloud
  models. Nothing needs editing in the repo.
- To fix the address, model or key, write `HOTKEYS_MODEL_URL`, `HOTKEYS_MODEL` and `HOTKEYS_MODEL_KEY` lines to
  `~/.config/rob-hotkeys/model.env` and restart the service. Do this if they have several servers, or if their Ollama
  models are all under 5 GB (those are only used when named). With an address set, the model is loaded at login.
- Small models do worse than word matching. See "Which model" in `README.md` before suggesting one.
- Never point it at a server on another machine without telling the person that their questions and shortcuts go there.
- `install/rob-hotkeys-curated.service` runs `%h/Projects/omarchy-hotkeys/tools/check_curated.py`. If
  this clone is somewhere else, change that path.
- Port `18111` on 127.0.0.1 must be free for the daemon (`ss -ltn | grep 18111` shows nothing). It is
  also written in `plugin/rob.hotkeys/Api.js`; change both if needed.

Then show the person this list of changes and ask for a yes:

- Copies the committed `hotkeys/` and `apps/` folders to `~/.local/share/rob-hotkeys` and builds the
  keymap in `~/.cache/rob-hotkeys/`.
- Copies the plugin to `~/.config/omarchy/plugins/rob.hotkeys` and puts its icon on the right of the bar.
- Installs `rob-hotkeys.service`, `rob-hotkeys-curated.service` and `rob-hotkeys-curated.timer` in
  `~/.config/systemd/user`, enables them and starts the daemon.
- Copies `hotkeys-bindrecord.lua` and `hotkeys-usage.lua` into `~/.config/hypr/`.
- Adds one line to `~/.config/hypr/hyprland.lua` (before `require("default.hypr.omarchy")`).
- Appends the Super-hold block and one `dofile` line to `~/.config/hypr/bindings.lua`.
- Backs up each Hyprland file before editing it, as `name.bak.<unix time>`.
- Reloads Hyprland and restarts the Omarchy shell.
- From then on, `hotkeys-usage.lua` writes a line to `~/.local/state/rob-hotkeys/usage.log` each time a
  known shortcut is pressed (time, window class, key combination). Ordinary typing is never written.
  Tell the person this plainly.

## 3. Install

From the root of this repo, after the person says yes:

```
./install/install.sh
```

It is safe to run again. It needs no sudo. It prints `done` at the end. Show the person any error and the
output of `hyprctl configerrors` (the script runs it).

## 4. Check it works

- `systemctl --user status rob-hotkeys` is active.
- `curl -s 127.0.0.1:18111/health` answers.
- `curl -s '127.0.0.1:18111/search?q=move+window+to+workspace+3'` returns results. Look at the `source`
  field: `qwen` means the model ranked them; `words` means it fell back to word matching, and `note` says
  why (`model busy`, `model offline` or `no model match`). `/health` shows which model was found.
- `grep -c "rob.hotkeys: hold Super" ~/.config/hypr/bindings.lua` prints 1.
- Ask the person to try: hold Super for about a second (cheat sheet), add Shift (fewer, larger keys),
  double-tap Super (search box), type a question, press Esc.
- If a Super action shows "Runtime error in lua", read `~/.local/state/rob-hotkeys/lua-errors.log`.

## 5. Tell the person how to undo it

Give them these steps. They have not been tested as a script, so do them one at a time.

```
systemctl --user disable --now rob-hotkeys.service rob-hotkeys-curated.timer
rm ~/.config/systemd/user/rob-hotkeys.service ~/.config/systemd/user/rob-hotkeys-curated.service ~/.config/systemd/user/rob-hotkeys-curated.timer
systemctl --user daemon-reload
```

- In `~/.config/hypr/bindings.lua`, delete the block that starts with `-- rob.hotkeys: hold Super for the
  cheat sheet` and the two lines that load `hotkeys-usage.lua`.
- In `~/.config/hypr/hyprland.lua`, delete the two lines that load `hotkeys-bindrecord.lua`.
- The `.bak.<time>` copies can be restored instead, if nothing else changed in those files since.
- `rm ~/.config/hypr/hotkeys-bindrecord.lua ~/.config/hypr/hotkeys-usage.lua` and `hyprctl reload`.
- Remove the `rob.hotkeys` entry from the bar (in `~/.config/omarchy/shell.json`, under the bar's right
  section), then `rm -rf ~/.config/omarchy/plugins/rob.hotkeys` and `omarchy restart shell`.
- `rm -rf ~/.local/share/rob-hotkeys ~/.cache/rob-hotkeys ~/.local/state/rob-hotkeys ~/.config/rob-hotkeys`
