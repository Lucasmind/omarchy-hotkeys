"""Usage learning for the rob-hotkeys helper (SPEC-phase4.md).

The Hyprland Lua plugin (install/hypr-usage.lua) writes one line per
shortcut use to ``~/.local/state/rob-hotkeys/usage.log``:
``unix_time<TAB>window_class<TAB>combo``. This module turns that log into
per-shortcut counts, serves them to the search daemon, and ranks word
matches by what Rob actually uses.

Run as ``python3 -m hotkeys.usage [--log PATH] [--keymap PATH] [--top 20]``
for a cheat-sheet report. Python standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

from hotkeys.collect import TERMINAL_LAYERS

__all__ = [
    "parse_log",
    "attribute",
    "count",
    "usage_bonus",
    "UsageStore",
    "main",
]

# --- Log parsing ---------------------------------------------------------------


def parse_log(lines) -> list:
    """Parse log lines into ``(time, window_class, combo)`` tuples.

    Lines with fewer than 3 tab-separated fields or a non-integer time are
    skipped; extra fields are ignored.
    """
    records = []
    for raw in lines:
        line = str(raw).rstrip("\n")
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        try:
            when = int(parts[0])
        except ValueError:
            continue
        records.append((when, parts[1], parts[2]))
    return records


# --- Attribution ------------------------------------------------------------------


def attribute(keymap: dict, window_class: str, combo: str):
    """Which entry id gets the credit for ``combo`` in ``window_class``.

    1. Candidates: entries whose combo equals ``combo``. None -> None.
    2. An omarchy entry with ``consumes`` wins (Hyprland takes the key
       first); lowest id if several.
    3. Otherwise apps whose ``match.class`` regexes search the window class:
       if one is the outermost terminal, walk TERMINAL_LAYERS outermost
       first and credit the first layer that has a candidate (the inner
       apps run inside the terminal, so the class is the terminal's);
       else credit the lowest-id candidate of a matched app.
    4. Otherwise a non-consuming omarchy candidate (lowest id).
    5. Otherwise None.
    """
    candidates = [entry for entry in keymap.get("entries", [])
                  if entry.get("combo") == combo]
    if not candidates:
        return None

    # 2. A consuming omarchy bind takes the key before anything else.
    for entry in sorted(candidates, key=lambda e: e["id"]):
        if entry.get("app") == "omarchy" and entry.get("consumes"):
            return entry["id"]

    # 3. Which apps does the window class match?
    apps = keymap.get("apps", {})
    matched = []
    for app_id, meta in apps.items():
        if app_id == "omarchy":
            continue
        patterns = (meta or {}).get("match", {}).get("class") or []
        for pattern in patterns:
            try:
                if re.search(pattern, window_class or ""):
                    matched.append(app_id)
                    break
            except re.error:
                continue
    if matched:
        if any(app in TERMINAL_LAYERS[0] for app in matched):
            # The window is the terminal itself (or a program inside it):
            # the key reaches the terminal first, then the multiplexer,
            # then the program inside that.
            for layer in TERMINAL_LAYERS:
                layer_ids = [entry["id"] for entry in candidates
                             if entry.get("app") in layer]
                if layer_ids:
                    return min(layer_ids)
        else:
            matched_set = set(matched)
            app_ids = [entry["id"] for entry in candidates
                       if entry.get("app") in matched_set]
            if app_ids:
                return min(app_ids)

    # 4. Non-consuming omarchy binds are the last resort.
    fallback = [entry["id"] for entry in candidates
                if entry.get("app") == "omarchy" and not entry.get("consumes")]
    return min(fallback) if fallback else None


# --- Counting ------------------------------------------------------------------------


def count(keymap: dict, records, since: int | None = None) -> dict:
    """Entry id -> uses for ``records`` (time, class, combo) tuples.

    Records before ``since`` are skipped; unattributed records are dropped.
    """
    counts = {}
    for when, window_class, combo in records:
        if since is not None and when < since:
            continue
        entry_id = attribute(keymap, window_class, combo)
        if entry_id is None:
            continue
        counts[entry_id] = counts.get(entry_id, 0) + 1
    return counts


def usage_bonus(n: int) -> int:
    """Search bonus for an entry used ``n`` times: 0, 1 (1..9), or 2 (10+)."""
    if n >= 10:
        return 2
    if n >= 1:
        return 1
    return 0


# --- Incremental store ---------------------------------------------------------------


class UsageStore:
    """Thread-safe counts read incrementally from the usage log.

    ``refresh()`` reads only the bytes added since the last refresh. If the
    file shrank (rotated/truncated) it starts again from 0 and the counts
    reset. A missing file means no counts. A partial last line (no trailing
    newline) is left for the next refresh.
    """

    def __init__(self, path: str, keymap: dict):
        self._path = str(path)
        self._keymap = keymap
        self._lock = threading.Lock()
        self._offset = 0
        self._counts = {}
        self._total = 0
        self._since = None

    def _reset(self) -> None:
        self._offset = 0
        self._counts = {}
        self._total = 0
        self._since = None

    def _add(self, when: int, window_class: str, combo: str) -> None:
        entry_id = attribute(self._keymap, window_class, combo)
        if entry_id is None:
            return
        self._counts[entry_id] = self._counts.get(entry_id, 0) + 1
        self._total += 1
        if self._since is None or when < self._since:
            self._since = when

    def refresh(self) -> None:
        with self._lock:
            try:
                size = os.path.getsize(self._path)
            except OSError:
                self._reset()  # missing file means no counts
                return
            if size < self._offset:
                self._reset()  # rotated or truncated: start over
            try:
                with open(self._path, "rb") as handle:
                    handle.seek(self._offset)
                    data = handle.read()
            except OSError:
                self._reset()
                return
            # A partial last line stays in the file: do not consume its
            # bytes, so the next refresh reads them with the rest.
            cut = data.rfind(b"\n")
            if cut + 1 < len(data):
                data = data[:cut + 1]
            if not data:
                return
            for record in parse_log(
                    data.decode("utf-8", "replace").split("\n")):
                self._add(*record)
            self._offset += len(data)

    def clear(self) -> None:
        """Forget everything counted so far."""
        with self._lock:
            try:
                os.truncate(self._path, 0)
            except FileNotFoundError:
                pass
            self._reset()

    def counts(self) -> dict:
        with self._lock:
            return dict(self._counts)

    def total(self) -> int:
        with self._lock:
            return self._total

    def since(self):
        with self._lock:
            return self._since

    def set_keymap(self, keymap: dict) -> None:
        """Recount the whole file against a rebuilt keymap (ids may change)."""
        with self._lock:
            self._keymap = keymap
            self._reset()
        self.refresh()


# --- CLI ---------------------------------------------------------------------------------


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="hotkeys.usage",
        description="Report the most used shortcuts and the unused ones.",
    )
    parser.add_argument(
        "--log",
        default=str(Path.home() / ".local" / "state" / "rob-hotkeys" / "usage.log"),
        help="usage log path (default: %(default)s)")
    parser.add_argument(
        "--keymap",
        default=str(Path.home() / ".cache" / "rob-hotkeys" / "keymap.json"),
        help="keymap path (default: %(default)s)")
    parser.add_argument("--top", type=int, default=20,
                        help="number of rows to show (default: %(default)s)")
    args = parser.parse_args(argv)

    keymap = json.loads(Path(args.keymap).read_text(encoding="utf-8"))
    store = UsageStore(args.log, keymap)
    store.refresh()
    counts = store.counts()
    total = store.total()
    since = store.since()
    apps = keymap.get("apps", {})
    entries = keymap.get("entries", [])
    by_id = {entry["id"]: entry for entry in entries}

    if since is not None:
        day = datetime.fromtimestamp(since).strftime("%Y-%m-%d")
        print(f"Most used ({total} uses since {day}):")
    else:
        print(f"Most used ({total} uses):")
    for entry_id in sorted(counts, key=lambda i: (-counts[i], i))[:args.top]:
        entry = by_id.get(entry_id)
        if entry is None:
            continue  # stale id from an old keymap; unattributed anyway
        name = (apps.get(entry.get("app")) or {}).get("name", entry.get("app", ""))
        print(f"{counts[entry_id]:>4}  {entry['combo']:<22} "
              f"{entry['action']:<30} ({name})")

    super_binds = [entry for entry in entries
                   if entry.get("app") == "omarchy"
                   and entry.get("combo", "").startswith("SUPER")]
    never = sorted((entry for entry in super_binds
                    if counts.get(entry["id"], 0) == 0),
                   key=lambda e: e["id"])
    print(f"Never used: {len(never)} of {len(super_binds)} "
          f"Omarchy Super shortcuts, e.g.")
    for entry in never[:10]:
        print(f"     {entry['combo']:<22} {entry['action']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())