#!/usr/bin/env python3
"""Add the rob.hotkeys lines to the Hyprland config, or take them out again.

    python3 install/hypr_config.py add | remove

Each file is backed up as name.bak.<unix time> before it is changed, and put
back if Hyprland reports new config errors. Symlinks are followed. Lines left
by older versions of the installer, which had no markers, are replaced.
"""

import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

BEGIN = "-- >>> rob.hotkeys >>>\n"
END = "-- <<< rob.hotkeys <<<\n"
ANCHOR = 'require("default.hypr.omarchy")'
RECORD = (BEGIN + "-- Remembers what each bind does (pass-through), so Enter in the search can run it.\n"
          'pcall(dofile, os.getenv("HOME") .. "/.config/hypr/hotkeys-bindrecord.lua")\n' + END + "\n")
OLD = (
    # hyprland.lua
    r"-- rob\.hotkeys: record what each bind does[^\n]*\n[^\n]*hotkeys-bindrecord\.lua[^\n]*\n\n?",
    # bindings.lua: the hold block, with the empty line the installer put before it
    r"\n?-- rob\.hotkeys: hold Super for the cheat sheet.*?\{ non_consuming = true \}\)\n"
    r"(?:-- Shift \(while Super is held\)[^\n]*\n)?",
    r"\n?-- rob\.hotkeys: count which shortcuts get used[^\n]*\n[^\n]*hotkeys-usage\.lua[^\n]*\n",
)


def strip(text: str) -> str:
    """``text`` without anything this tool added, now or in an older version."""
    mark = re.escape(BEGIN) + ".*?" + re.escape(END)
    text = re.sub(mark + r"\n(?=[^\n]*" + re.escape(ANCHOR) + ")", "", text, flags=re.S)
    text = re.sub(r"(?:(?<=\n)\n)?" + mark, "", text, flags=re.S)
    for pattern in OLD:
        text = re.sub(r"(?m:^)" + pattern if not pattern.startswith(r"\n?") else pattern,
                      "", text, flags=re.S)
    return text


def add_record(text: str) -> str | None:
    """hyprland.lua with the recorder before Omarchy's defaults; None if they are not loaded there."""
    text = strip(text)
    at = re.search(r"^" + re.escape(ANCHOR), text, re.M)
    return text[:at.start()] + RECORD + text[at.start():] if at else None


def add_binds(text: str, block: str) -> str:
    text = strip(text)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + "\n" + BEGIN + block.rstrip("\n") + "\n" + END


def config_errors() -> str:
    out = subprocess.run(["hyprctl", "configerrors"], capture_output=True, text=True).stdout.strip()
    return "" if out == "no errors" else out


def main(argv) -> int:
    if argv not in (["add"], ["remove"]):
        print(__doc__)
        return 2
    hypr = Path.home() / ".config" / "hypr"
    main_file, binds_file = (hypr / "hyprland.lua").resolve(), (hypr / "bindings.lua").resolve()
    old = {path: path.read_text(encoding="utf-8") for path in (main_file, binds_file)}
    if argv == ["add"]:
        block = (Path(__file__).parent / "hypr-bindings.lua").read_text(encoding="utf-8")
        with_record = add_record(old[main_file])
        if with_record is None:
            print(f"WARNING: {main_file} has no line {ANCHOR}\n"
                  "  Everything works except pressing Enter on a shortcut in the search.")
        new = {main_file: old[main_file] if with_record is None else with_record,
               binds_file: add_binds(old[binds_file], block)}
    else:
        new = {path: strip(text) for path, text in old.items()}
    before, backups = config_errors(), {}
    for path in old:
        if new[path] != old[path]:
            backups[path] = path.with_name(f"{path.name}.bak.{int(time.time())}")
            shutil.copy2(path, backups[path])
            path.write_text(new[path], encoding="utf-8")
            print(f"changed {path} (backup: {backups[path].name})")
        else:
            print(f"no change needed in {path}")
    subprocess.run(["hyprctl", "reload"], capture_output=True)
    time.sleep(0.5)
    errors = config_errors()
    if errors and errors != before:
        for path, backup in backups.items():
            shutil.copy2(backup, path)
        subprocess.run(["hyprctl", "reload"], capture_output=True)
        print(f"Hyprland rejected the change, so both files were put back:\n{errors}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
