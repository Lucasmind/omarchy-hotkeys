# Task: better search answers (Omarchy menu entries, synonyms, longer waits)

## Why
Rob searched "screensaver" and "screen settings" and got nothing useful. Two causes:
1. Some things have no shortcut at all; they live in the Omarchy menu (opened with SUPER + SPACE). "Screensaver" is
   System › Screensaver. Search must cover the menu, not only keys.
2. While a coding subagent uses Extensa, Qwen cannot answer within 0.6 s, so search falls back to word matching, which
   misses words like "screen" -> "display". Word matching needs synonyms, and the plugin needs a way to wait longer.

## 1. collect.py: index the Omarchy menu
- `strip_jsonc(text: str) -> str`: remove `//` comments (outside strings only; a `//` inside a string such as a URL stays) and
  trailing commas before `}` or `]`, so `json.loads` works. Fixture: `tests/fixtures/omarchy_menu.jsonc` (a real copy).
- `parse_menu(items: dict, open_combo: str = "SUPER + SPACE") -> list[dict]` takes the parsed object (id -> item):
  - The tree comes from dotted ids: `"system.screensaver"`'s parent is `"system"`. The label path is the labels from the top
    to the item, joined with `" › "` (U+203A with spaces), e.g. `"System › Screensaver"`,
    `"Appearance › Branding › Screensaver › Edit Text"`. A missing ancestor's label falls back to its last id segment, capitalized.
  - Make an entry for every item that has an `action` or a `target` (rows that do something). Skip submenus (no action, no
    target) and skip every id whose first segment is `install`, `remove` or `apps` (long package/app lists).
  - Entry fields: `app: "omarchy-menu"`, `chords: [open_combo]`, `combo: open_combo`, `action: <label path>`,
    `category: "Menu"`, `source: "menu"`, `consumes: False`, `collisions: []`. Also add `"menu_id": <id>`.
  - Duplicate label paths (e.g. two rows with the same path) are kept once (the first).
- `build_keymap` gets two optional sources: `menu` (str, the default JSONC text) and `menu_user` (str, the user's extension
  JSONC). Parse both; the user's items override or add to the default by id (`dict.update`), then `parse_menu`. The apps table
  gets `"omarchy-menu": {"name": "Omarchy menu", "match": {"always": true}}` when there is at least one menu entry. Menu entries
  go after all other entries (they get the highest ids).
- `main()` reads `$OMARCHY_PATH/default/omarchy/omarchy-menu.jsonc` (OMARCHY_PATH default `/usr/share/omarchy`) and
  `~/.config/omarchy/extensions/omarchy-menu.jsonc` if present; `--fixtures` uses `tests/fixtures/omarchy_menu.jsonc` only.
- `find_collisions` ignores entries with `source == "menu"`. `combos_text` leaves them out.

## 2. daemon.py
- `numbered_lines`: a menu entry's line is `f"{id}: [Omarchy menu] {action}"` (no combo).
- `word_search` synonyms: module constant `SYNONYMS: dict[str, list[str]]`. For each query token, besides its normal score
  (3/2/1 as now), check its synonyms: if any synonym equals one of the entry's words, the token scores at least 2. (Take the
  max of the normal score and the synonym score.) Include at least these (both directions where it makes sense):
  screen: display, monitor · display: monitor, screen · monitor: display, screen · settings/setting/preferences/config:
  setup, menu · wallpaper: background · background: wallpaper · picture/photo/image: screenshot, capture ·
  sound/audio: volume, audio, sound · quiet/silence: mute · quit/exit: close · kill: close, force · browser/web: chrome ·
  terminal/shell/console: terminal, ghostty · record/recording: screenrecord, record · sleep/idle/away: idle, lock, suspend ·
  screensaver: screensaver, idle, lock · wifi/internet/network: network, wifi · keyboard/language/layout: input, language ·
  colors/colour/dark/light: theme · bigger/larger/zoom/scale: scaling, zoom · power/shutdown/restart/reboot: system, power,
  shutdown, reboot · clipboard: clipboard, paste, copy · emoji: emojis, emoji · notes/notification: notification, notifications.
  Synonyms apply to every token including the unfinished last one (only exact equality with an entry word counts).
- `GET /search` takes an optional `deadline` parameter (seconds, float). Clamp to 0.2..30. Absent or invalid -> the
  Searcher's default (0.6). `Searcher.search(query, apps=None, deadline_s=None)` gains the keyword argument.
  Latest-wins still applies: a newer search cancels a waiting one.

- `SYSTEM_PROMPT_HEAD` becomes exactly (one sentence added at the end of the first paragraph):
  ```
  You find keyboard shortcuts on this Linux desktop (Omarchy/Hyprland) and its apps. Below is the numbered list of every shortcut. The user's question may be unfinished because they are still typing: guess what they are asking for. Reply with ONLY the numbers of the best matching lines, best first, at most 5, comma-separated. No other text. Prefer a real shortcut; when no shortcut does it, give the matching [Omarchy menu] lines.

  ```
  (Update the tests that check the old text.)
- Entries keep `menu_id` in `/keymap` (the plugin's Enter key runs `omarchy menu summon <menu_id>`).

## Tests
- strip_jsonc: comment lines, end-of-line comments, `//` inside a string kept, trailing commas.
- parse_menu on the fixture: `"System › Screensaver"` exists with `menu_id == "system.screensaver"`; no ids under
  install./remove./apps.; a submenu without action is not an entry; a 3-level path is right.
- build_keymap with menu + menu_user: a user item overrides a default label; menu entries come last; no menu entry has
  collisions; combos_text has no menu paths.
- word_search: "screen settings" finds an entry whose action contains "Display" or "Monitor" (fixtures) via synonyms; a direct
  word match still beats a synonym match.
- numbered_lines menu format.
- /search with `deadline=0.3` against a slow fake (2 s) returns quickly with "model busy"; with `deadline=5` it returns
  source "qwen"; `deadline=999` is clamped (a fake that answers after 1 s still succeeds).
- All existing tests keep passing.

## Done means
`python3 -m unittest discover -s tests` passes; `python3 -m hotkeys.collect` on the real machine prints a menu count > 100.
List the files you changed and say DONE.
