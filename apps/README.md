# Curated app keymap files

Each `*.json` file in this directory describes the keyboard shortcuts of one
app that has no machine-readable source of its own (browsers, editors, ...).
`hotkeys/collect.py` reads them in filename order and merges them into
`keymap.json` alongside the Hyprland, Herdr, tmux and Ghostty bindings.

## Format

```json
{
  "app": "chrome",
  "name": "Google Chrome",
  "match": {"class": ["^google-chrome$"]},
  "bindings": [
    {"combo": "Ctrl+T", "action": "New tab"},
    {"combo": "Ctrl+K > Ctrl+S", "action": "Example sequence"}
  ]
}
```

| Key | Required | Meaning |
|---|---|---|
| `app` | yes | App id. Must be unique; used as the key in the `apps` table of `keymap.json`. |
| `name` | yes | Human-readable app name, shown in collision messages and the overlay. |
| `match` | yes | How to tell this app is focused. Any object; e.g. `{"class": ["^google-chrome$"]}` (window class regexes), `{"process": ["herdr"]}` (process names), or `{"always": true}`. |
| `bindings` | yes | List of shortcuts. |

Each binding:

| Key | Required | Meaning |
|---|---|---|
| `combo` | yes | One chord, normalized by the collector (separators `+` or spaces, modifier aliases SUPER/WIN/META/MOD4/LOGO/CMD, CTRL/CONTROL, ALT/MOD1/OPTION, SHIFT; `Enter`→`Return`, `Esc`→`Escape`, `Del`→`Delete`, punctuation like `,` → `COMMA`). A literal `+` key is written `PLUS`. `" > "` separates the steps of a sequence, e.g. `"Ctrl+K > Ctrl+S"`. |
| `action` | yes | Human-readable description, e.g. `"New tab"`. The category is derived from it unless the binding overrides it. |
| `category` | no | Override for the derived category (`Workspaces`, `Windows`, `Capture`, `Media`, `System`, `Apps & menus`). |

## Freshness

These lists are written by hand from the apps' documentation, so they go
stale when an app changes its shortcuts. Each file carries a `freshness`
block saying when and against which version it was last verified (the
collector ignores unknown keys):

```json
"freshness": {
  "checked": "2026-12-26",
  "version_cmd": ["pacman", "-Q", "google-chrome"],
  "checked_version": "159.0.8154.107",
  "docs": "https://support.google.com/chrome/answer/157179"
}
```

| Key | Meaning |
|---|---|
| `checked` | The date (`YYYY-MM-DD`) the bindings were last re-checked against the docs. |
| `version_cmd` | Command whose output contains the installed version. Never run Chrome itself: `google-chrome-stable --version` crashed with the Wayland flags on the build machine, so Chrome uses `pacman -Q`. |
| `checked_version` | The installed version at the time of the last check. |
| `docs` | Where the shortcuts were read from, for the next re-check. |

`tools/check_curated.py` compares each file against today: it flags a file
when `checked` is 90 or more days old, or when the installed version's
major/minor differs from `checked_version`. A weekly user timer
(`install/rob-hotkeys-curated.timer`) runs it and notifies you when any list
is stale — at that point, re-check the docs, update the bindings and bump
`checked` / `checked_version`.

## Rules

- One file per app; the file name does not matter, only `app`.
- Entries from these files get `source: "curated"` and `consumes: true`.
- A single-chord entry whose first chord matches a consuming Hyprland binding
  is marked as a collision ("Hyprland takes this key first"), because
  Hyprland grabs the key before the app sees it.