#!/usr/bin/env python3
"""Keep the hand-written keymaps in apps/ fresh (SPEC-curated.md).

Reads every ``apps/*.json`` curated keymap file and reports why it needs a
re-check: it was last checked 90 or more days ago, or the installed version
of the app has moved to a new major/minor. Exits 1 when anything is stale,
0 otherwise, so the weekly systemd timer can remind without alarming.
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

# The apps folder next to tools/, resolved from __file__ so the tool works
# from any cwd.
APPS_DIR = Path(__file__).resolve().parent.parent / "apps"

_VERSION_RE = re.compile(r"\d+(?:\.\d+)+")


def version_of(output: str) -> str | None:
    """The first run of digits and dots with at least one dot, or None.

    "Google Chrome 159.0.8154.107 " -> "159.0.8154.107"
    "2.1.349 (Claude Code)"        -> "2.1.349"
    """
    match = _VERSION_RE.search(output or "")
    return match.group(0) if match else None


def major_minor(v: str) -> tuple[int, int]:
    """The first two numbers of a version: "159.0.8154.107" -> (159, 0)."""
    nums = []
    for part in v.split("."):
        try:
            nums.append(int(part))
        except ValueError:
            break
        if len(nums) == 2:
            break
    while len(nums) < 2:
        nums.append(0)
    return (nums[0], nums[1])


def _default_run(cmd: list) -> str | None:
    """Run *cmd*, returning its stdout, or None if it fails, is missing,
    or takes longer than 5 seconds."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True,
                                timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def check(app_file: dict, today: date, run=_default_run) -> list[str]:
    """Reasons this curated app file needs a re-check; empty if fine."""
    name = app_file.get("name", app_file.get("app", "?"))
    freshness = app_file.get("freshness")
    if not freshness:
        return [f"{name}: no freshness info"]

    reasons = []
    try:
        checked = date.fromisoformat(freshness.get("checked", ""))
    except ValueError:
        checked = None
    if checked is not None:
        days = (today - checked).days
        if days >= 90:
            reasons.append(f"{name}: last checked {days} days ago")

    version_cmd = freshness.get("version_cmd")
    checked_version = freshness.get("checked_version")
    if version_cmd and checked_version:
        output = run(version_cmd)
        installed = version_of(output) if output else None
        if installed and major_minor(installed) != major_minor(checked_version):
            reasons.append(f"{name}: version {checked_version} -> {installed}")
    return reasons


def _notify(reasons: list[str]) -> None:
    body = "\n".join(reasons) + "\nAsk Claude to re-check apps/*.json."
    try:
        subprocess.run(["notify-send", "-a", "Hotkeys",
                        "Hotkey lists need a check", body],
                       capture_output=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        pass


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Report curated keymaps that need a re-check.")
    parser.add_argument("--apps-dir", default=str(APPS_DIR),
                        help="folder with the curated *.json files "
                             "(default: the apps folder next to tools/)")
    parser.add_argument("--notify", action="store_true",
                        help="also send a desktop notification when stale")
    args = parser.parse_args(argv)

    today = date.today()
    reasons = []
    for path in sorted(Path(args.apps_dir).glob("*.json")):
        try:
            app_file = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            reasons.append(f"{path.name}: unreadable ({exc})")
            continue
        reasons.extend(check(app_file, today))

    if reasons:
        for reason in reasons:
            print(reason)
        if args.notify:
            _notify(reasons)
        return 1
    print("Curated keymaps are up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())