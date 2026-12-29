# Task: keymap collector (`hotkeys/collect.py`)

## Goal
Build one normalized list of every keyboard shortcut on this Omarchy desktop: Hyprland/Omarchy bindings, Herdr, tmux, Ghostty, and curated app files. Mark collisions, and write the list to `keymap.json`. A search daemon and a shell plugin will read this file later, so the names and shapes below are a contract.

## Where
- Create `hotkeys/__init__.py` (empty) and `hotkeys/collect.py`.
- Create `tests/test_collect.py`.
- Create `apps/README.md`, describing the curated app file format below.
- Read first: the fixtures in `tests/fixtures/`. They are real output from this machine:
  - `hyprctl_binds.json` (`hyprctl binds -j`)
  - `herdr_print.txt` (`omarchy menu herdr keybindings --print`)
  - `tmux_print.txt` (`omarchy menu tmux keybindings --print`)
  - `ghostty_keybinds.txt` (`ghostty +list-keybinds`)
  - `omarchy_print.txt`, for reference only
- Python 3 standard library only. No third-party packages. Do not edit or delete the fixtures.

## Interface (exact names; other code relies on them)

### `normalize_combo(text: str) -> str`
Turns one chord into canonical form. Modifiers come first, in the order `SUPER`, `CTRL`, `ALT`, `SHIFT`, followed by the key, all joined with `" + "`.
- Input separators can be `+` with or without spaces, or spaces between modifiers. For example `"SUPER SHIFT + 3"`, `"super+shift+3"` and `"Ctrl+Shift+T"` all work.
- Modifier aliases:
  - `SUPER`: SUPER, WIN, META, MOD4, LOGO, CMD
  - `CTRL`: CTRL, CONTROL
  - `ALT`: ALT, MOD1, OPTION
  - `SHIFT`: SHIFT
- Keys are uppercased, with these aliases:
  - `ENTER` becomes `RETURN`; `ESC` becomes `ESCAPE`; `DEL` becomes `DELETE`.
  - `PGUP` and `PRIOR` become `PAGE_UP`; `PGDN` and `NEXT` become `PAGE_DOWN`.
  - `LEFT MOUSE BUTTON` becomes `MOUSE:272`; `RIGHT MOUSE BUTTON` becomes `MOUSE:273`.
  - Single punctuation characters become names: `,` COMMA, `.` PERIOD, `/` SLASH, `;` SEMICOLON, `'` APOSTROPHE, `[` BRACKETLEFT, `]` BRACKETRIGHT, `-` MINUS, `=` EQUAL, `` ` `` GRAVE, `\` BACKSLASH.
- A literal `+` key is written as the word `PLUS`.
- The result never repeats a modifier. Raise `ValueError` for empty text or text with no key.
- Examples:

| Input | Output |
|---|---|
| `"SUPER SHIFT + 3"` | `"SUPER + SHIFT + 3"` |
| `"ctrl+shift+,"` | `"CTRL + SHIFT + COMMA"` |
| `"alt + enter"` | `"ALT + RETURN"` |
| `"Shift+Super+t"` | `"SUPER + SHIFT + T"` |
| `"XF86AudioRaiseVolume"` | `"XF86AUDIORAISEVOLUME"` |

### `combo_from_modmask(modmask: int, key: str) -> str`
Hyprland modmask bits: 1 SHIFT, 4 CTRL, 8 ALT, 64 SUPER. Other bits are ignored. Builds the chord, then returns `normalize_combo` of it. Examples: `(65, "3")` gives `"SUPER + SHIFT + 3"`, and `(0, "Print")` gives `"PRINT"`.

### `categorize(action: str) -> str`
The first matching rule wins. Matching ignores case and looks for substrings.
1. `"workspace"`: `"Workspaces"`
2. any of `window, float, fullscreen, focus, swap, resize, move, group, split, pseudo, tile`: `"Windows"`
3. any of `screenshot, record, capture, color picker`: `"Capture"`
4. any of `volume, brightness, audio, mute, media, play, track, mic`: `"Media"`
5. any of `lock, power, suspend, reboot, shutdown, idle, notification`: `"System"`
6. otherwise: `"Apps & menus"`

### Entry shape
Every parser returns a list of entry dicts with exactly these keys. Ids are added later.

| Key | Type | Meaning |
|---|---|---|
| `app` | str | `"omarchy"`, `"herdr"`, `"tmux"`, `"ghostty"`, or a curated app id |
| `chords` | list[str] | Each item comes from `normalize_combo`. More than one means a sequence, such as a prefix key followed by a key |
| `combo` | str | `" then ".join(chords)` |
| `action` | str | Human-readable description |
| `category` | str | `categorize(action)` for every source |
| `source` | str | `"hyprland"`, `"print"`, `"ghostty"` or `"curated"` |
| `consumes` | bool | False only for Hyprland binds with `non_consuming: true`; True for everything else |
| `collisions` | list | Starts as `[]` |

### `parse_hyprctl(binds: list[dict]) -> list[dict]`
- Skip binds whose `key` starts with `"switch:"`.
- For mouse binds, `key` is like `"mouse:272"`. `normalize_combo` uppercases it to `"MOUSE:272"`.
- Skip a bind with `release: true` if a non-release bind with the same chord exists. These are the release halves of push-to-talk style holds.
- `action` is `description`, or `f"{dispatcher} {arg}"`.strip() when the description is empty.
- `app` is `"omarchy"` and `source` is `"hyprland"`.
- Keep the input order.

### `parse_print(text: str, app: str) -> list[dict]`
Parses Omarchy's `--print` menus for herdr and tmux. Each line is `LEFT → RIGHT`, where `→` is U+2192 with whitespace around it. Blank lines are ignored.
- **First line:** it starts with `PREFIX`, and RIGHT is the prefix key. RIGHT may hold alternatives separated by `" / "`; use the first. Produce an entry with `chords=[prefix]` and `action="Prefix key"`.
- **Other lines:** LEFT may hold alternatives separated by `" / "`. Make one entry per alternative, each with action RIGHT. An alternative that starts with `PREFIX + ` becomes `chords=[prefix, normalize_combo(rest)]`; any other alternative becomes `[normalize_combo(alt)]`.
- `source` is `"print"`.
- Example from herdr: `PREFIX + SHIFT + P / ALT + UP → Previous workspace` gives two entries, with chords `["CTRL + SPACE", "SHIFT + P"]` and `["ALT + UP"]`.

### `parse_ghostty(text: str) -> list[dict]`
- Each line is `keybind = TRIGGER=ACTION`. Split at the first `=` after `keybind = ` whose left side is not empty. The trigger itself may be `=`, as in `ctrl+==...`: if the trigger part ends with `+`, the `=` belongs to the trigger.
- Strip trigger prefixes `global:`, `all:`, `unconsumed:` and `performable:`. They may be stacked.
- A trigger with `>` is a sequence: split on `>` and normalize each part.
- The action is made readable:
  - Without a parameter: `copy_to_clipboard` becomes `"Copy to clipboard"` (underscores to spaces, first letter capital).
  - With a parameter: `goto_split:left` becomes `"Goto split (left)"`.
- Skip exact duplicates, where both trigger and action are the same.
- `app` is `"ghostty"` and `source` is `"ghostty"`.

### Curated app files: `load_app_file(path) -> tuple[str, dict, list[dict]]`
The JSON file has this format:

```json
{"app": "chrome", "name": "Google Chrome", "match": {"class": ["^google-chrome$"]},
 "bindings": [{"combo": "Ctrl+T", "action": "New tab"}, {"combo": "Ctrl+K > Ctrl+S", "action": "Example sequence"}]}
```

- Returns `(app, {"name": ..., "match": ...}, entries)`.
- A `combo` with `" > "` is a sequence.
- `source` is `"curated"`. `category` comes from `categorize`, unless the binding has its own `"category"`.

### `find_collisions(entries: list[dict]) -> None`
Entries already have `id`. Fill each entry's `collisions` with `{"id": other_id, "reason": str}`. Add each pair once per entry and never pair an entry with itself. "Hyprland entries" means entries with `source == "hyprland"`. Rules:

1. **Two Hyprland entries with the same `combo`, both with `consumes` True.**
   - Each gets `f"Same key as: {other_action} (Omarchy)"`.
   - (Revised after review: `parse_hyprctl` now merges binds that share a key and `consumes` value into one entry, actions joined with `" + "`, because Hyprland runs all of them. So this rule only fires for entries built some other way. Letter keys in tmux's menu are case-sensitive: `PREFIX + C` means Shift+C.)
2. **An app entry against a Hyprland entry.** The app entry is any entry whose `source` is not `"hyprland"`, with either `len(chords) == 1` or `action == "Prefix key"`. It collides when its `chords[0]` equals the `combo` of a Hyprland entry with `consumes` True.
   - The app entry gets `f"Hyprland takes this key first: {hypr_action}"`.
   - The Hyprland entry gets `f"Also {app_name}: {app_action}"`.
3. **Two entries of the same non-omarchy `app` with the same `combo` but different `action`.**
   - Each gets `f"Same key as: {other_action} ({app_name})"`.

4. **(Added in review) Terminal layers.** `TERMINAL_LAYERS = [("ghostty",), ("herdr", "tmux"), ("claude-code",)]`, outermost first. A consuming single-chord entry of an outer layer hides the same first chord from every app in a deeper layer: the inner entry gets `f"{outer_app_name} takes this key first: {outer_action}"`, the outer one `f"Also {inner_app_name}: {inner_action}"`. Ghostty actions that start with `csi `, `text `, `esc ` or `end search` forward the key or only act in search, so they hide nothing.

`app_name` comes from the `apps` table in the output, described below.

### `build_keymap(sources: dict) -> dict`
`sources` has these keys. Any of them may be missing or None, in which case that source is skipped:
- `"hyprctl"`: list
- `"herdr"`: str
- `"tmux"`: str
- `"ghostty"`: str
- `"apps_dir"`: path to a folder of `*.json` curated files, read in filename order

It returns:

```json
{"version": 1, "generated": "<ISO 8601 UTC>",
 "apps": {"omarchy": {"name": "Omarchy", "match": {"always": true}},
          "herdr": {"name": "Herdr", "match": {"process": ["herdr"]}},
          "tmux": {"name": "tmux", "match": {"process": ["tmux"]}},
          "ghostty": {"name": "Ghostty", "match": {"class": ["^com\\.mitchellh\\.ghostty$"]}},
          "<curated id>": {"name": "...", "match": {...}}},
 "entries": [ ... ]}
```

- `apps` lists only the apps that have entries.
- Entries are ordered omarchy, herdr, tmux, ghostty, then curated, and keep their order within each source.
- `id` runs 1, 2, 3… across all entries.
- `find_collisions` runs last.

### `main(argv=None) -> int`, run as `python3 -m hotkeys.collect`
- Options:
  - `--out PATH`: default `~/.cache/rob-hotkeys/keymap.json`. Create the parent folders.
  - `--apps-dir DIR`: default `apps` beside the `hotkeys` package.
  - `--fixtures DIR`: read the four fixture files named above instead of running commands.
- Without `--fixtures`, run these with a 10 s timeout each:
  - `hyprctl binds -j`
  - `omarchy menu herdr keybindings --print`
  - `omarchy menu tmux keybindings --print`
  - `ghostty +list-keybinds`

  A failing command prints `warning: <source> skipped: <reason>` to stderr, and that source is skipped.
- Writes the JSON with an indent of 1. Prints one line, then returns 0:
  `f"{n} entries ({per-app counts as app=count, comma-separated}), {c} with collisions -> {path}"`

## Tests
- Write `tests/test_collect.py` using `unittest`. Cover every example above, each collision rule, and a full build from the fixtures.
- Run: `cd ~/Projects/omarchy-hotkeys && python3 -m unittest discover -s tests -v`
- Hidden acceptance tests will also check these functions against the fixtures.

## Done means
All the tests you ran pass, no fixture was changed, and `python3 -m hotkeys.collect --fixtures tests/fixtures --out /tmp/keymap-test.json` runs and prints its summary line. Then list the files you changed and say DONE.
