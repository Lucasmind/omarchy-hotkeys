# Task: usage learning (`hotkeys/usage.py`, plus small changes to collect.py and daemon.py)

## Goal
Hyprland now writes one line per shortcut Rob uses (Claude wrote that part: `install/hypr-usage.lua`). Turn that log into
per-shortcut counts, serve them to the plugin, and let word search prefer shortcuts Rob actually uses.

## Input
- Log `~/.local/state/rob-hotkeys/usage.log`, one line per use: `unix_time<TAB>window_class<TAB>combo`, e.g.
  `1798312345\tcom.mitchellh.ghostty\tCTRL + SPACE then X` or `1798312346\t\tSUPER + RETURN` (class may be empty).
  Lines with fewer than 3 tab-separated fields or a non-integer time are skipped. Extra fields are ignored.
- The keymap (`keymap.json`, as built by `hotkeys/collect.py`). Use `collect.TERMINAL_LAYERS`.

## 1. collect.py: write the combos list
`main()` also writes `combos.txt` in the same folder as `--out`: the sorted, de-duplicated set of every entry's `combo` and every
entry's `chords[0]`, one per line, ending with a newline. Add a function `combos_text(keymap: dict) -> str` that returns that
text, and use it. (The Lua logger only records combos in this file.)

## 2. hotkeys/usage.py (new, stdlib only)
- `parse_log(lines: Iterable[str]) -> list[tuple[int, str, str]]` -> (time, class, combo), skipping bad lines, stripping `\n`.
- `attribute(keymap: dict, window_class: str, combo: str) -> int | None` - which entry gets the credit:
  1. Candidates: entries whose `combo` equals `combo`. None -> return None.
  2. A candidate with `app == "omarchy"` and `consumes` True wins (Hyprland takes the key first). Lowest id if several.
  3. Otherwise find the apps whose `match.class` regexes `re.search` the window class.
     - If one of them is a terminal app (in `TERMINAL_LAYERS[0]`), walk the layers outermost first
       (`TERMINAL_LAYERS`, e.g. ghostty, then herdr/tmux, then claude-code) and return the candidate of the first layer that
       has one (lowest id within a layer). The inner apps run inside the terminal, so the class is the terminal's.
     - Else return the lowest-id candidate whose app is one of the matched apps.
  4. Otherwise a non-consuming omarchy candidate (lowest id).
  5. Otherwise None.
- `count(keymap, records, since: int | None = None) -> dict[int, int]` - entry id -> uses (records before `since` skipped,
  unattributed ones dropped).
- `usage_bonus(n: int) -> int` - 0 for 0, 1 for 1..9, 2 for 10 or more.
- `class UsageStore`:
  - `__init__(self, path: str, keymap: dict)`
  - `refresh(self) -> None` reads only the bytes added since the last refresh (remember the offset). If the file shrank
    (rotated/truncated) start again from 0 and reset the counts. A missing file means no counts. A partial last line (no
    trailing newline) is left for the next refresh.
  - `counts(self) -> dict[int, int]`, `total(self) -> int`, `since(self) -> int | None` (time of the first counted record).
  - `set_keymap(self, keymap)` recounts the whole file (ids change when the keymap is rebuilt).
  - Thread-safe (one lock).
- CLI `python3 -m hotkeys.usage [--log PATH] [--keymap PATH] [--top 20]` prints:
  ```
  Most used (N uses since YYYY-MM-DD):
     42  SUPER + RETURN         Terminal                       (Omarchy)
  ...
  Never used: M of K Omarchy Super shortcuts, e.g.
         SUPER + CTRL + E       Emojis
  ```
  (top `--top` rows by count, ties by lower id; then the count of omarchy entries whose combo starts with `SUPER` that have no
  uses, and up to 10 of them in id order. App name in parentheses from `keymap["apps"]`.)

## 3. daemon.py
- `word_search(..., usage: dict | None = None)` (keyword argument, default None): an entry with score above 0 gets
  `+ usage_bonus(usage.get(id, 0))`. Everything else unchanged; existing tests must keep passing.
- The daemon owns a `UsageStore` (path from a new `--usage-log` option, default `~/.local/state/rob-hotkeys/usage.log`).
  `/words` and the words list inside `Searcher.search` pass `usage=store.counts()` after `store.refresh()`.
  The Qwen prompt does NOT change (it must stay byte-identical for the prompt cache) and the Qwen order is kept as is.
- `GET /usage` -> `{"counts": {"<id>": n, ...}, "total": N, "since": int|null, "top": [ids of the 20 most used]}`
  (JSON object keys are strings). Refresh before answering.
- `POST /reload` also calls `store.set_keymap(new_keymap)`.

## Tests (`tests/test_usage.py`, plus additions to the existing test files; unittest; no network except 127.0.0.1)
- parse_log: good line, empty class, bad time, too few fields.
- attribute, with a small hand-made keymap: omarchy consuming wins over an app; class match picks the app; a ghostty-class window
  with a key bound by both ghostty and herdr credits ghostty, and a key bound only by herdr and claude-code credits herdr; no
  match -> None; a non-consuming omarchy entry is the last resort.
- count with `since`.
- UsageStore: incremental refresh (append two lines, refresh, append one, refresh -> 3); partial last line; truncation resets.
- usage_bonus edges (0, 1, 9, 10).
- word_search: with equal scores, the used entry comes first.
- combos_text on a small keymap.
- Daemon test: `/usage` with a temp log file.

## Done means
All tests pass (`python3 -m unittest discover -s tests`), and `python3 -m hotkeys.usage` runs against the real files.
List the files you changed and say DONE.
