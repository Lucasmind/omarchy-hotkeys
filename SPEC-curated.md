# Task: keep the hand-written keymaps fresh (`tools/check_curated.py`)

## Goal
`apps/chrome.json` and `apps/claude-code.json` were written by hand from the apps' documentation. They go stale when the apps
change their shortcuts. Rob wants a reminder to re-check them: when the app's version moves on, or every 90 days.

## 1. New fields in each `apps/*.json` (add them to both files; the collector ignores unknown keys)
```json
"freshness": {
  "checked": "2026-12-26",
  "version_cmd": ["google-chrome-stable", "--version"],
  "checked_version": "159.0.8154.107",
  "docs": "https://support.google.com/chrome/answer/157179"
}
```
- chrome: as above.
- claude-code: `"version_cmd": ["claude", "--version"]`, `"checked_version": "2.1.349"`,
  `"docs": "https://code.claude.com/docs/en/interactive-mode"`, checked `2026-12-26`.
Keep the rest of each file unchanged (same bindings, same order, 2-space indent). Document the block in `apps/README.md`.

## 2. `tools/check_curated.py` (stdlib only)
- `version_of(output: str) -> str | None`: the first run of digits and dots with at least one dot, e.g.
  `"Google Chrome 159.0.8154.107 "` -> `"159.0.8154.107"`, `"2.1.349 (Claude Code)"` -> `"2.1.349"`, no match -> None.
- `major_minor(v: str) -> tuple[int, int]`: first two numbers (`"159.0.8154.107"` -> (159, 0); `"7"` -> (7, 0)).
- `check(app_file: dict, today: datetime.date, run=subprocess-runner) -> list[str]`: reasons this file needs a re-check, empty
  if fine. `run(cmd) -> str | None` returns the command's stdout or None if it fails or is missing (5 s timeout). Reasons
  (exact strings):
  - `f"{name}: last checked {days} days ago"` when `days >= 90`.
  - `f"{name}: version {old} -> {new}"` when the installed version's (major, minor) differs from `checked_version`'s.
  - Nothing about the version when the command fails, or when there is no `freshness` block (then only: 
    `f"{name}: no freshness info"`).
- CLI `python3 tools/check_curated.py [--apps-dir apps] [--notify]`: prints each reason on its own line, or
  `"Curated keymaps are up to date."`. Exit status 1 if any reason, else 0. With `--notify` and at least one reason, also run
  `notify-send -a Hotkeys "Hotkey lists need a check" "<reasons joined by newline>\nAsk Claude to re-check apps/*.json."`
  (ignore errors from notify-send).
- Default `--apps-dir` is the `apps` folder next to `tools/` (resolve from `__file__`, so it works from any cwd).

## 3. systemd user units in `install/`
- `rob-hotkeys-curated.service`: `Type=oneshot`, `ExecStart=/usr/bin/python3 %h/Projects/omarchy-hotkeys/tools/check_curated.py --notify`,
  and `SuccessExitStatus=0 1` (a stale list is not a failure).
- `rob-hotkeys-curated.timer`: `OnCalendar=weekly`, `Persistent=true`, `RandomizedDelaySec=1h`, `WantedBy=timers.target`.
Do not install or enable them (Claude does that).

## Tests (`tests/test_check_curated.py`, unittest, no real commands: pass a fake `run`)
version_of examples above; major_minor; 89 vs 90 days; same major.minor but new patch -> no reason; minor change -> reason;
failing command -> no version reason; missing freshness block; CLI exit codes with a temp apps dir and both JSON files still
load with `collect.load_app_file`.

## Done means
All tests pass (`python3 -m unittest discover -s tests`), `python3 tools/check_curated.py` runs. List files changed, say DONE.
