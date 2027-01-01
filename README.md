# Hotkeys helper for Omarchy

A small keyboard helper for Omarchy, the Arch Linux and Hyprland desktop.

- **Hold Super** and a see-through cheat sheet appears. It shows the Omarchy keys and the keys of the apps open on this workspace.
- **Double-tap Super** and a search box opens. Ask in plain English, like "move window to workspace 3". You get the right hotkey, or the menu item when there is no hotkey.
- **Clashing keys show in red**, with what they clash with.
- **Add Shift while holding Super** and the sheet narrows to the Super+Shift keys, drawn larger.

A local AI model answers the search. Nothing leaves your machine.

It was built in episode two of Vibe Lab (youtube.com/@VibeLabbing). Claude Code planned and checked the work. A local model, Qwen, wrote much of the code.

> Screenshot: not included yet. The plan is one picture of the cheat sheet and one of the search box.

## What you need

- **Omarchy with Lua Hyprland config and shell plugins.** The tool edits `~/.config/hypr/hyprland.lua` and `~/.config/hypr/bindings.lua`, and installs a plugin for the Omarchy shell. It was built on the Omarchy release current in December 2026. Older releases with `.conf` files will not work.
- **Python 3.10 or newer.** No extra packages.
- **A local model server (optional, but it is what makes the search smart).** Without one, the search still works with plain word matching.

### The model server

You do not have to set anything up here. When you open the search, the tool looks for a model on your machine, in this order:

1. A running **Omarchy local model** (`omarchy models start`)
2. **Ollama**, on port 11434
3. **LM Studio**, on port 1234
4. Any other OpenAI-compatible server on port 8080 (llama.cpp), 8000 (vLLM) or 18101 (the build machine's own)

If it finds none, you get plain word matching, and it looks again later. It only looks on your own machine, and it never picks one of Ollama's cloud models. `curl -s 127.0.0.1:18111/health` shows what it found.

The model loads when you open the search, not when you hold Super. The first question after that can take a while.

**To choose for yourself**, right-click the bar icon and use "Look for models to add to this list". For a server on another port or one that needs a key, create `~/.config/rob-hotkeys/model.env` with any of these lines, then run `systemctl --user restart rob-hotkeys`:

```
HOTKEYS_MODEL_URL=http://127.0.0.1:11434
HOTKEYS_MODEL=gemma4
HOTKEYS_MODEL_KEY=only-if-your-server-needs-one
```

If you set the address, only that server is used, and its model is loaded at login and kept ready. An address on another machine works too, but then your questions and the list of shortcuts go to that machine.

### Which model

The model has to read the whole list of shortcuts, about 12,000 tokens, and pick the right lines. Small models are bad at that. This is 20 questions on one laptop (Ollama 0.40.26):

| | Right answer first | Right answer in the top five |
|---|---|---|
| No model, word matching | 7 | 13 |
| `qwen3:1.7b` | 2 | 4 |
| `qwen3:4b` | 0 | 0 |
| `qwen3:8b` | 11 | 12 |
| `gemma4` (6.6 GB) | 16 | 17 |
| Qwen4-35B-A3B (EXL3, 3.17 bits), own engine | 19 | 20 |

So the tool only picks an Ollama model of 5 GB or more by itself: one that is already loaded, or else the smallest. You can still name a smaller one. LM Studio does not report sizes, so there it takes the loaded model, whatever its size.

Running the model on the graphics chip matters a lot. There, `gemma4` read the list in 14 seconds and then answered in about 0.4. On the processor alone, even `qwen3:1.7b` needed about two minutes for the first answer. On this laptop's built-in Intel graphics, Ollama used the processor until I set `OLLAMA_IGPU_ENABLE=1` for it.

The Ollama path was tested with the real thing. The Omarchy local model and LM Studio paths follow their documentation and are only covered by unit tests so far.

## Install

Clone the repo, then run the installer. It needs no sudo and is safe to run again.

```
git clone https://github.com/Lucasmind/omarchy-hotkeys ~/Projects/omarchy-hotkeys
cd ~/Projects/omarchy-hotkeys
./install/install.sh
```

It checks the requirements first and stops before changing anything if one is missing. The clone can be in any folder, but keep it: the weekly check runs from there.

The installer does this:

- Copies the committed code (`git archive HEAD`) to `~/.local/share/rob-hotkeys`. The service runs this copy, so commit your own edits before installing.
- Builds the keymap in `~/.cache/rob-hotkeys/`.
- Copies the plugin to `~/.config/omarchy/plugins/rob.hotkeys` and puts its icon on the right of the bar.
- Installs the search daemon as a systemd user service and starts it. Also installs a weekly timer (and its service) that checks the hand-written app lists.
- In `~/.config/hypr`:
  - Copies in `hotkeys-bindrecord.lua` and `hotkeys-usage.lua`.
  - Adds a marked block to `hyprland.lua` that loads the first one before Omarchy's defaults. It remembers what each key bind does, so Enter in the search can run a shortcut.
  - Adds a marked block to the end of `bindings.lua` with the Super-hold binds. It also loads the second file.
- Backs up `hyprland.lua`, `bindings.lua` and `shell.json` before it edits them, as `name.bak.<time>`. If Hyprland reports a new config error, it puts the Hyprland files back.
- Reloads Hyprland and restarts the shell.

The daemon uses port 18111 on your own machine. If something else has it, the installer says so. Pick another with `HOTKEYS_PORT=18112 ./install/install.sh`; it is remembered for the next time.

### Uninstall

```
./install/uninstall.sh            # keeps your settings and the usage log
./install/uninstall.sh --purge    # deletes those too
```

It takes out the marked blocks, the services, the plugin and the bar icon. The `.bak.<time>` files stay.

### Let your coding agent install it

You can paste this to Claude Code, or another coding agent, from inside the cloned folder:

```
Install the Omarchy hotkeys helper in this folder for me. Follow AGENTS.md step by step.
Check the requirements first and ask me about my local model server instead of assuming.
Show me everything it will change and wait for my yes before you change anything.
After installing, check it works, and tell me how to undo it.
```

`AGENTS.md` holds the full instructions: the checks, the questions to ask you, the install, a test, and how to undo it.

## Using it

**Hold Super.** After a moment a full-screen cheat sheet appears. It shows the Omarchy keys and the keys of the apps on this workspace. On an empty workspace it shows how to launch your most used apps. Let go of Super to hide it.

**Add Shift while you hold Super.** The sheet narrows to the Super+Shift keys, drawn larger.

**Red means a clash.** Another binding takes that key first, or two bindings share it. The line says which.

**Double-tap Super, or click the keyboard icon in the bar.** The search box opens under the bar, ready to type. A tap counts when Super goes up within 0.3 seconds; two taps must land within 0.4 seconds.

**Type a question.** Word matches show at once. The model's ranking replaces them a moment later. You do not have to finish typing; the list narrows as you go.

**Pick a line with the arrow keys and press Enter.**

- An Omarchy menu item opens, as if you had picked it from the menu (Super+Space).
- An Omarchy shortcut runs.
- An app shortcut (Chrome, tmux and so on) cannot run from the box. The box just closes.

**Esc closes the search.**

**Press a shortcut, drag a window or switch workspace while holding Super,** and the sheet gets out of the way until you let go.

**"Most used" and "×N".** The tool counts the shortcuts you use and lists your favourites first.

### Settings

**Right-click the keyboard icon in the bar.**

| Setting | Default | |
|---|---|---|
| On/off switch | on | Off stops the cheat sheet and the double tap. The icon is dimmed and still opens the search. |
| Hold Super for | Normal | Quick 0.3 s, Normal 0.7 s, Relaxed 1 s. |
| Show over full-screen windows | off | Steam games never show it. |
| Count my shortcuts | on | See "About the usage counter". Reset deletes the counts. |
| AI model for the search | Automatic | "Look for models to add to this list" adds the ones served on your machine right now. You can also turn the model off. |

They are saved in `~/.config/rob-hotkeys/settings.json`. If `model.env` names a server or a model, that wins over the panel.

### What it knows about

- Omarchy and Hyprland bindings, read live with `hyprctl binds -j`.
- Omarchy menu entries, from Omarchy's menu file.
- Herdr and tmux, from Omarchy's `--print` menus.
- Ghostty, from `ghostty +list-keybinds`.
- Chrome and Claude Code, from hand-written lists in `apps/`. A weekly check sends a notification when the app's version moves on or 90 days pass.

### About the usage counter

`hotkeys-usage.lua` runs inside Hyprland and sees key presses. It only writes a key combination that is already a known shortcut (the list in `~/.cache/rob-hotkeys/combos.txt`). Ordinary typing is never written. Each line in `~/.local/state/rob-hotkeys/usage.log` is a time, a window class and a key combination. To stop it, turn off "Count my shortcuts" in the settings.

## How it was built

It was built in one day, 26 December 2026, by Claude Code (Opus) working with a local Qwen model as a sub-agent. The work had three parts:

1. **Claude planned.** It asked what the tool should do, wrote `DESIGN.md`, and wrote a short spec for each piece (`SPEC-*.md`).
2. **The local model built.** Qwen, running in its own terminal on the same machine, wrote the well-bounded parts from those specs: the keymap collector, the search daemon, usage counting, search quality, the freshness check, the JavaScript tests and the first README. The bigger parts took it 6 to 12 minutes each.
3. **Claude checked.** It reviewed Qwen's work, tested it live, and fixed what was wrong. It also built the parts that are hard to specify: the shell plugin, the Hyprland Lua, and the installer.

One check mattered most. Claude had written the Chrome and Claude Code lists from memory. When asked "are you sure about the rest?", it checked them against the official pages and removed several wrong keys.

By the last token count, late in the build, Qwen had written about as many output tokens as Claude (about 233,000 against 227,000).

The prompts used, word for word, are in [`prompts/`](prompts/README.md). The specs and design notes are in the repo root.

## How this differs from the video

These changes were made after the episode was recorded, for this public copy:

- **It finds your model server by itself.** In the video it only talked to the build machine's own server on port 18101. That still works, and is the last place it looks. Ollama is asked through its own API, because its default context is too short for the list of shortcuts.
- **Holding Super no longer wakes the model.** Only opening the search does, unless you set `HOTKEYS_MODEL_URL`.
- **Slow models give whole answers.** The daemon used to stop reading when a model paused for more than 0.05 seconds between words.
- **The search says "AI match" instead of "Qwen"**, since it may be another model.
- **The service no longer waits for `extensa-subagent.service`**, which only exists on the build machine.
- **There is a settings panel.** Right-click the bar icon. In the video a right click opened the search, like a left click.
- **The sheet hides once you press a shortcut**, drag a window or switch workspace, and stays away from full-screen windows and Steam games. In the video it stayed until you let go of Super.
- **The usage counter can be turned off and reset**, and it names keys by your keyboard layout. It used to assume a US keyboard.
- **There is an uninstaller**, and the installer no longer needs the clone to be in `~/Projects/omarchy-hotkeys`.
- **A fresh install loads `hotkeys-usage.lua`.** The first public installer skipped it, so Shift, the double tap and the counter did not work. If Shift does nothing for you, `git pull` and run the installer again.
- **The daemon no longer answers web pages.** In the video it sent `Access-Control-Allow-Origin: *`, so any website open in your browser could have read its answers. That header is gone. The daemon now refuses any request that carries a web `Origin` header, or whose `Host` is not `127.0.0.1:<port>` or `localhost:<port>` (this also blocks DNS-rebinding tricks). The shell plugin, `curl` and the tests send neither, so they work as before. `SPEC-phase2.md` still describes the old header, as it was written.
- **`/reload` is guarded.** It gets the same checks, runs one at a time (a second request while one runs gets `409`), and on failure returns a plain `reload failed` instead of the collector's error text. The full error goes to the service log (`journalctl --user -u rob-hotkeys`).
- **The installer's `--extensa` option is gone.** It set up the build machine's own model server.
- **The token-counting script is not included.** It read the build machine's own session logs.

The two daemon changes are covered by unit tests. They have not yet been tried against the live Omarchy shell.

## Rough edges

- **On/Off menu pairs.** The search lists both "Screensaver On" and "Screensaver Off", but both run the same toggle. Enter on "On" while it is already on turns it off.
- **App shortcuts cannot run from the search.** Only Omarchy menu items and Omarchy shortcuts run with Enter.
- **The keymap does not refresh itself.** If you change a binding, rebuild it (see below).
- **Search is slow while the model is busy.** The model serves one request at a time. If another job is using it, the box keeps the word matches and asks again with a longer wait.
- **Only left Super** works for the hold and the double tap.
- **Apps without a list show no keys.** Only the sources above are covered.
- **Omarchy updates may break Enter on shortcuts.** It works by wrapping Omarchy's bind function. Errors go to a log and never break Hyprland.
- **Names.** The plugin id is `rob.hotkeys` and files are named `rob-hotkeys`. Rename them if you like; the name appears in the plugin, the installer, the Lua files and the units.

## Troubleshooting

| Symptom | Check |
|---|---|
| Search says the model is busy | Another job is using the model. Word matches stay; the box asks again with a 20 s wait. The first question after a start is the slowest. |
| Search says the model is offline | No model server was found, or it refused the question. `journalctl --user -u rob-hotkeys` says which one it tried and why it failed. Word matching still works. |
| Nothing happens on double-tap | Tap quicker. Check it is on in the settings. Check `hyprctl repl 'return type(rob_hotkeys.super_press)'` prints `function`; if not, run the installer again. Check the error log below. |
| "Runtime error in lua" | Hyprland hides the message. The real error is in `~/.local/state/rob-hotkeys/lua-errors.log`. |
| Shortcuts missing or stale | `cd ~/.local/share/rob-hotkeys && python3 -m hotkeys.collect`, then `curl -X POST 127.0.0.1:18111/reload`. |
| Search says the daemon is not running | `systemctl --user status rob-hotkeys` and `journalctl --user -u rob-hotkeys`. |
| Want a usage report | `cd ~/.local/share/rob-hotkeys && python3 -m hotkeys.usage` |

### Files

- Keymap: `~/.cache/rob-hotkeys/keymap.json`
- Known shortcuts (what the counter may record): `~/.cache/rob-hotkeys/combos.txt`
- Settings: `~/.config/rob-hotkeys/settings.json`, and `model.env` next to it if you made one
- Usage log: `~/.local/state/rob-hotkeys/usage.log`
- Lua error log: `~/.local/state/rob-hotkeys/lua-errors.log`

## Adapting it

- **Add an app.** Write a JSON file in `apps/`. The format is in `apps/README.md`. Rebuild the keymap.
- **Change the text size.** `omarchy bar set rob.hotkeys fontScale 1.3 --json` (the default is 1.6).
- **Change the port.** `HOTKEYS_PORT=18112 ./install/install.sh`.
- **Use a different model.** Any model that can pick line numbers from a list should do. Smaller models will be faster and less exact.

## Layout

- `hotkeys/`: the Python side. `collect.py` builds the keymap, `daemon.py` serves search, `usage.py` counts use.
- `plugin/rob.hotkeys/`: the Omarchy shell plugin (QML): bar icon, search panel, overlay.
- `install/`: the installer and uninstaller, Hyprland Lua files and systemd user units.
- `apps/`: hand-written keymaps.
- `tools/check_curated.py`: the weekly freshness check.
- `tests/`: unit tests, with sample outputs from a real machine in `tests/fixtures/`.
- `DESIGN.md`, `SPEC-*.md`: the design and the specs written for the local model.
- `prompts/`: the prompts that built it.

## Tests

```
python3 -m unittest discover -s tests
```

The tests need no network and no model. `tests/test_js.py` runs the JavaScript tests with Node, and `tests/test_install.py` the Lua ones with Lua, if they are installed. With Node 22 it fails because `node --test` does not take a folder there; run `node --test tests/js/api.test.mjs` instead.

## Licence

MIT. See `LICENSE`.
