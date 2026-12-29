# Hotkeys helper for Omarchy: design (draft 2026-12-26)

> This is the design document Claude wrote and kept up to date during the build, lightly edited for
> publication (machine-specific details removed). "Extensa" is the local model server on the build
> machine; "Qwen4" is the local model it served.

A native Omarchy shell plugin (`rob.hotkeys`). It answers "what's the key for…?" instantly, and shows the hotkeys that matter on the current workspace while Super is held.

## What Rob sees

1. **Tray icon** in the top bar (right side). Click it to open a small search box under the bar. Type a question in plain English ("move window to workspace 3", "split the terminal"). The best matching key combinations appear under the box as you type, biggest first. Esc closes it.
2. **Hold Super** (1 s, Rob's choice, so quick Super+key combos never flash it) to get a transparent full-screen cheat sheet. It is context aware: it shows Omarchy/Hyprland keys plus the keys of the apps open on the current workspace, for example Herdr and Chrome. Letting go of Super hides it.
3. **Hold Super+Shift** to filter the sheet to the Super+Shift combinations only, drawn larger.
4. **Collisions in red.** If an app's shortcut is taken by a Hyprland binding, so the app never gets it, or two bindings share a combination, the entry is red and says what it clashes with.
5. **Large type by default.** Font size is a setting.

## How it works

```
 Sources                     Index (built offline)               Plugin (QML, in omarchy-shell)
 hyprctl binds -j        ─┐                                       ┌─ tray icon + popup search
 omarchy menu * --print  ─┼─► collector ─► keymap.json ─┐         ├─ Super-hold overlay (layer shell,
 apps/*.json (curated)   ─┘   + collisions             ├─► daemon ┤    no keyboard focus)
 Qwen4 on Extensa (prefix-cached) ◄──────────────────────┘  (unix  └─ hyprctl activeworkspace/clients
                                                           socket)    for context
```

- **Collector** (Python CLI). Reads all key sources into one normalized list: combo, action, app, source and category. It finds collisions, and runs again whenever the bindings or app files change.
  - **Sources:** Hyprland bindings with Omarchy's descriptions, Herdr and tmux from Omarchy's `--print` menus, and curated JSON files for other apps.
  - **First curated apps:** Chrome, Ghostty, Claude Code, and the browsers in use.
- **Fast search ("System 1"), Qwen4 only (Rob, 2026-12-26): no second model.**
  - **How:** the whole numbered keymap (~340 lines, ~8K tokens) is a fixed prompt prefix that stays in Extensa's prompt cache. Each question adds ~20 tokens. Thinking is off and the answer is only line numbers ("48, 58, 42"), so Qwen reads almost nothing new and writes only a few tokens.
  - **Measured 2026-12-26 on the build machine:** 145-280 ms per question with the prefix cached, best match right on 9 of 9 test questions. A cold prefix took 5.6 s once.
  - **Guesses while you type (Rob, 2026-12-26):** each pause of about 100 ms sends the unfinished question. Qwen is told it may be incomplete, guesses what you are after, and returns up to 5 keys. Stop typing when the right one appears; each new character narrows the list.
    - **Only the latest text counts.** At most one request is in flight. A newer keystroke abandons the older request, and a reply for older text is thrown away.
    - **Measured 2026-12-26:** 0.2-0.35 s per partial question. "scr", "vol" and "clip" already had the right key first; "move window to" listed workspace 1-5; "move window to workspace 5" had the exact key first.
    - **Planned:** the guesses lean towards the apps on the current workspace and, once usage learning exists (phase 4), the keys used most.
  - **Instant first answer:** the plugin shows plain word matches from the keymap the moment you type (under 1 ms, no model). Qwen's ranking replaces them about 0.2 s later. Queries are sent after a short pause in typing (~150 ms) or on Enter.
  - **Keep it warm:** the daemon re-sends the prefix when the keymap changes and after Extensa wakes from idle sleep, so a question never pays the cold cost.
  - **Extensa busy or off:** Extensa serves one request at a time. If a subagent is mid-request, or the server is asleep or stopped, the answer can be slow. The search waits at most ~0.5 s, then keeps the word matches and shows "model busy". It never starts Extensa itself, because that holds the GPU and ~18 GB RAM.
  - **Optional:** Qwen can also write extra phrasings for each binding offline, to make the word matches better when Qwen is busy.
- **Overlay:**
  - A layer-shell window that never takes keyboard focus, so Super combinations still reach Hyprland.
  - Shown and hidden by `o.bind_hold` on Super, the same helper push-to-talk dictation uses. A second hold bind filters to Super+Shift.
  - It reads the current workspace's windows (`hyprctl clients`) to choose which apps' keys to show.
- **Learning what Rob uses (phase 2):** every Omarchy binding goes through `o.bind`, so a small wrapper in Rob's `bindings.lua` can count which bindings fire. This needs no keylogger and records Hyprland bindings only. The overlay can then put the most-used keys first, and suggest keys for things done by hand.

## Who builds what

Claude designs, writes the specs, builds the parts that are hard to specify, reviews everything and takes over if the local model gets stuck. The local subagent (Qwen on Extensa, one task at a time in its own terminal pane) builds the well-bounded pieces:

| Piece | Builder |
|---|---|
| Collector: sources, normalization, collision detection, tests | Local |
| Curated app keymap files (checked by Claude against each app's own docs) | Local, then Claude |
| Phrasing generator (batch calls to Extensa) | Local |
| Search daemon: prompt build, Extensa client, warm-up, fallback, socket, latency test | Local, Claude reviews |
| QML plugin: tray, popup search, overlay, Super/Super+Shift hold, theming | Claude |
| Hyprland hold bindings, install script, end-to-end test | Claude |
| Usage counting (phase 2) | Local |

## Phases

1. **Collector and index.** Output: `keymap.json` with collisions; Claude checks it against `omarchy menu keybindings`.
2. **Search daemon.** Plain-English queries: word matches at once, Qwen ranking in ~0.3 s, measured on a test set of questions.
3. **Plugin.** Tray and search, then the Super-hold overlay with context and red collisions, then Super+Shift.
4. **Usage learning.**

## Decisions log
- **2026-12-26, Rob:**
  - Qwen4 does the search; no second model.
  - The Super hold delay is 1 s.
  - Search as you type, with guesses narrowing as Rob types.
  - Extensa starts at login, and ~18 GB of RAM is held.
- **2026-12-26, Claude, while Rob was out (change any of these):**
  - Plugin id `rob.hotkeys`, tray icon in the bar's right section.
  - The daemon (port 18111) and Extensa run as systemd user services started at login.
  - Overlay type is large by default (a `fontScale` setting), with Super+Shift drawn larger still.
  - The first curated app keymaps are Chrome and Claude Code, the apps Rob uses most beside the terminal.
  - Usage learning (phase 4) comes after phases 1-3 work end to end.
- **Super hold test (2026-12-26):** `o.bind_hold("Super_L", ..., {non_consuming = true})` fires on press and release. `o.bind_hold("SUPER + Shift_L", ...)` fires while Super is held. Normal Super combos keep working.

## Build log (2026-12-26)
- Phase 1 (collector): Qwen, low effort, 8 min. Claude review added: keycode-only binds (SUPER + 1..0, Copilot key), merging
  Hyprland binds that share a key (they all run, so not a clash), case-sensitive tmux letters, and a terminal-layer clash rule
  (Ghostty > Herdr/tmux > Claude Code). Live result: 483 keys, 20 real clashes (Ghostty Alt+1..9 hides tmux Alt+1..9; Herdr
  Ctrl+V hides Claude Code's image paste). Curated Chrome and Claude Code keymaps added by Claude.
- Phase 2 (daemon): Qwen, high effort, 12 min, 107 tests. Claude added stop words, warm-until-ready at login, and wake on open.
  Live: Qwen answers in 116-385 ms, right key first on every full question tried.
- Phase 3 (plugin, binds, units): Claude. Overlay shows one modifier layer at a time (Super: 46 keys, Super+Shift: 41) in
  columns across the whole screen, Super cap dropped; apps on the workspace get their 10 most useful keys, clashes first.
- Gotcha: the shell's plugin hot reload re-reads only the entry file; edits to Overlay.qml/SearchPanel.qml need
  `omarchy restart shell` (install.sh does a copy; restart the shell after it).
- Tokens: a small script logged Claude (paid) vs Qwen (local) token use for the whole build. It read the build machine's own session logs, so it is not included in the public copy.
- Chrome and Claude Code keymaps redone from the official pages (several wrong keys removed). A weekly check (SPEC-curated)
  flags them when the app's version moves or 90 days pass.
- Phase 4 (usage): Qwen, 6 min. Hyprland key hook (hotkeys-usage.lua) logs only known combos; /usage, "×N" in search,
  "Most used" in the overlay. Services now run a copy of HEAD (~/.local/share/rob-hotkeys), not the working tree.
- Search quality: Qwen, 7 min. 198 Omarchy menu items are searchable (shown as Super+Space › path); synonyms for the word
  fallback; `deadline` on /search. The panel retries with a 20 s wait when Qwen is busy and says so.
- Claude: double-tap Super opens the search (via the Super hold bind; Hyprland's key hook never sees Super). Enter runs the
  chosen row: menu items via `omarchy menu summon <id>`, Omarchy shortcuts via hotkeys-bindrecord.lua, a pass-through wrapper
  on hl.bind loaded before Omarchy's defaults that remembers each bind's action (228 of 249 runnable).
- Gotcha: Hyprland shows "Runtime error in lua" for an error in a key hook, without the text. Every hook now runs under
  pcall and writes errors to ~/.local/state/rob-hotkeys/lua-errors.log. `hyprctl repl '<lua>'` runs Lua in the live config.
