"""Keymap collector for the rob-hotkeys helper.

Builds one normalized list of every keyboard shortcut on this Omarchy
desktop: Hyprland/Omarchy bindings, Herdr, tmux, Ghostty, and curated app
files. Marks collisions and writes the list to keymap.json.

Run as ``python3 -m hotkeys.collect``. See SPEC-phase1.md for the contract.
Python standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

__all__ = [
    "normalize_combo",
    "combo_from_modmask",
    "categorize",
    "parse_hyprctl",
    "parse_print",
    "parse_ghostty",
    "strip_jsonc",
    "parse_menu",
    "load_app_file",
    "find_collisions",
    "build_keymap",
    "combos_text",
    "main",
]

# --- Normalization ---------------------------------------------------------

# Modifiers in canonical order, with their aliases.
_MOD_ALIASES = {
    "SUPER": "SUPER", "WIN": "SUPER", "META": "SUPER", "MOD4": "SUPER",
    "LOGO": "SUPER", "CMD": "SUPER",
    "CTRL": "CTRL", "CONTROL": "CTRL",
    "ALT": "ALT", "MOD1": "ALT", "OPTION": "ALT",
    "SHIFT": "SHIFT",
}
_MOD_ORDER = ("SUPER", "CTRL", "ALT", "SHIFT")

# Key aliases applied after uppercasing.
_KEY_ALIASES = {
    "ENTER": "RETURN",
    "ESC": "ESCAPE",
    "DEL": "DELETE",
    "PGUP": "PAGE_UP",
    "PRIOR": "PAGE_UP",
    "PGDN": "PAGE_DOWN",
    "NEXT": "PAGE_DOWN",
    "LEFT MOUSE BUTTON": "MOUSE:272",
    "RIGHT MOUSE BUTTON": "MOUSE:273",
    ",": "COMMA",
    ".": "PERIOD",
    "/": "SLASH",
    ";": "SEMICOLON",
    "'": "APOSTROPHE",
    "[": "BRACKETLEFT",
    "]": "BRACKETRIGHT",
    "-": "MINUS",
    "=": "EQUAL",
    "`": "GRAVE",
    "\\": "BACKSLASH",
}


def normalize_combo(text: str) -> str:
    """Turn one chord into canonical form.

    Modifiers come first, in the order SUPER, CTRL, ALT, SHIFT, followed by
    the key, all joined with " + ". Never repeats a modifier. Raises
    ValueError for empty text or text with no key.
    """
    if text is None:
        raise ValueError("empty chord")
    s = str(text).strip()
    if not s:
        raise ValueError(f"empty chord: {text!r}")

    # Multi-word mouse-button aliases.
    s = re.sub(r"(?i)\bleft mouse button\b", "MOUSE:272", s)
    s = re.sub(r"(?i)\bright mouse button\b", "MOUSE:273", s)
    # A literal '+' key written at the end of the chord ("ctrl++").
    s = re.sub(r"\+\+\s*$", " + PLUS", s)

    tokens: list[str] = []
    for part in re.split(r"\s*\+\s*|\s+", s):
        tokens.extend(t for t in part.split() if t and t != "+")
    if not tokens:
        raise ValueError(f"no key in chord: {text!r}")

    mods: list[str] = []
    others: list[str] = []
    for token in tokens:
        mod = _MOD_ALIASES.get(token.upper())
        if mod is not None:
            if mod not in mods:
                mods.append(mod)
        else:
            others.append(token)
    if not others:
        raise ValueError(f"no key in chord: {text!r}")

    key_raw = others[-1]
    extras = [t.upper() for t in others[:-1]]  # e.g. an app prefix like NAVIGATE
    key_upper = key_raw.upper()
    key = _KEY_ALIASES.get(key_upper, key_upper)

    ordered_mods = [m for m in _MOD_ORDER if m in mods]
    return " + ".join(ordered_mods + extras + [key])


def combo_from_modmask(modmask: int, key: str) -> str:
    """Build a chord from Hyprland modmask bits and a key name.

    Bits: 1 SHIFT, 4 CTRL, 8 ALT, 64 SUPER. Other bits are ignored.
    """
    parts: list[str] = []
    if modmask & 1:
        parts.append("SHIFT")
    if modmask & 4:
        parts.append("CTRL")
    if modmask & 8:
        parts.append("ALT")
    if modmask & 64:
        parts.append("SUPER")
    parts.append(str(key))
    return normalize_combo(" + ".join(parts))


# --- Categorization ---------------------------------------------------------

_CATEGORY_RULES = (
    (("workspace",), "Workspaces"),
    (("window", "float", "fullscreen", "focus", "swap", "resize", "move",
      "group", "split", "pseudo", "tile"), "Windows"),
    (("screenshot", "record", "capture", "color picker"), "Capture"),
    (("volume", "brightness", "audio", "mute", "media", "play", "track",
      "mic"), "Media"),
    (("lock", "power", "suspend", "reboot", "shutdown", "idle",
      "notification"), "System"),
)


def categorize(action: str) -> str:
    """Classify an action description. The first matching rule wins."""
    low = (action or "").lower()
    for keywords, category in _CATEGORY_RULES:
        if any(k in low for k in keywords):
            return category
    return "Apps & menus"


# --- Entry building ---------------------------------------------------------

_ENTRY_KEYS = ("app", "chords", "combo", "action", "category", "source",
               "consumes", "collisions")


def _entry(app: str, chords: list, action: str, source: str,
           consumes: bool = True, category: str | None = None) -> dict:
    return {
        "app": app,
        "chords": list(chords),
        "combo": " then ".join(chords),
        "action": action,
        "category": category if category is not None else categorize(action),
        "source": source,
        "consumes": consumes,
        "collisions": [],
    }


# --- Parsers ----------------------------------------------------------------


# XKB keycodes (evdev + 8) for binds Hyprland lists by keycode with an empty key name, such as Omarchy's
# SUPER + 1..0 workspace keys (code:10..19). Standard US layout positions.
KEYCODES = {**{10 + i: str((i + 1) % 10) for i in range(10)},
            20: "MINUS", 21: "EQUAL", 22: "BACKSPACE", 23: "TAB", 36: "RETURN", 9: "ESCAPE", 65: "SPACE",
            **{24 + i: c for i, c in enumerate("QWERTYUIOP")}, 34: "BRACKETLEFT", 35: "BRACKETRIGHT",
            **{38 + i: c for i, c in enumerate("ASDFGHJKL")}, 47: "SEMICOLON", 48: "APOSTROPHE", 49: "GRAVE",
            51: "BACKSLASH", **{52 + i: c for i, c in enumerate("ZXCVBNM")}, 59: "COMMA", 60: "PERIOD",
            61: "SLASH", 201: "F23"}


# The keys whose name depends on the keyboard layout: digits, letters, punctuation.
LAYOUT_KEYCODES = frozenset((*range(10, 22), *range(24, 36), *range(38, 50),
                             *range(51, 62), 94))


def xkb_keymap(run=subprocess.run) -> str:
    """The compiled keymap of Hyprland's first keyboard layout; "" if unknown."""
    command = ["xkbcli", "compile-keymap"]
    try:
        for flag in ("layout", "variant", "model"):
            out = run(["hyprctl", "getoption", f"input:kb_{flag}", "-j"],
                      capture_output=True, text=True, timeout=5).stdout
            value = str(json.loads(out).get("str") or "").split(",")[0].strip()
            if value and value != "[[EMPTY]]":
                command += [f"--{flag}", value]
        return run(command, capture_output=True, text=True, timeout=5).stdout
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return ""


def layout_text(keymap: str) -> str:
    """"evdev code<TAB>KEY" lines for the usage counter, which only sees key codes."""
    codes = {name: int(code) for name, code in
             re.findall(r"^\s*<(\w+)>\s*=\s*(\d+);", keymap, re.M)}
    lines = {}
    for name, body in re.findall(r"key\s+<(\w+)>\s*\{([^}]*)\}", keymap):
        # "[ z, Z ]", or 'type= "...", symbols[1]= [ z, Z ]'
        symbol = re.search(r"\[\s*(\w+)", re.sub(r"(symbols|actions)\[\w+\]", "", body))
        code = codes.get(name)
        if symbol and code in LAYOUT_KEYCODES:
            lines[code - 8] = symbol.group(1).upper()
    return "".join(f"{code}\t{key}\n" for code, key in sorted(lines.items()))


def parse_hyprctl(binds: list) -> list:
    """Parse the output of ``hyprctl binds -j``."""
    binds = binds or []

    def chord_of(bind: dict) -> str:
        key = str(bind.get("key") or "") or KEYCODES.get(int(bind.get("keycode") or 0), "")
        return combo_from_modmask(int(bind.get("modmask") or 0), key)

    # Chords of the non-release binds, to drop release halves of
    # push-to-talk style holds.
    active: set = set()
    for bind in binds:
        key = str(bind.get("key") or "")
        if key.startswith("switch:") or bind.get("release"):
            continue
        try:
            active.add(chord_of(bind))
        except ValueError:
            pass  # no usable key (e.g. empty key); skipped below too

    entries = []
    for bind in binds:
        key = str(bind.get("key") or "")
        if key.startswith("switch:"):
            continue
        try:
            chord = chord_of(bind)
        except ValueError:
            continue  # no key to build a chord from
        if bind.get("release") and chord in active:
            continue
        description = str(bind.get("description") or "").strip()
        if description:
            action = description
        else:
            action = f"{bind.get('dispatcher', '')} {bind.get('arg', '')}".strip()
        consumes = not bind.get("non_consuming", False)
        same = next((e for e in entries if e["combo"] == chord and e["consumes"] == consumes), None)
        if same is not None:
            # Hyprland runs every bind on a key (e.g. ALT + TAB focuses the next window and raises it),
            # so these are one key doing several things, not a clash.
            if action not in same["action"].split(" + "):
                same["action"] = f"{same['action']} + {action}"
                same["category"] = categorize(same["action"])
            continue
        entries.append(_entry("omarchy", [chord], action, "hyprland", consumes=consumes))
    return entries


_ARROW = "\u2192"  # →


def _cased_chord(text: str) -> str:
    """Like normalize_combo, but a lone uppercase letter key means Shift + letter (tmux is case-sensitive)."""
    chord = normalize_combo(text)
    last = text.replace("+", " ").split()[-1] if text.strip() else ""
    if len(last) == 1 and last.isalpha() and last.isupper() and "SHIFT" not in chord.split(" + "):
        parts = chord.split(" + ")
        chord = " + ".join(parts[:-1] + ["SHIFT", parts[-1]])
        chord = normalize_combo(chord)
    return chord


# Apps whose --print menu is case-sensitive about letter keys.
CASE_SENSITIVE_PRINT = {"tmux"}


def parse_print(text: str, app: str) -> list:
    """Parse Omarchy's ``--print`` keybinding menus (herdr, tmux).

    Each line is ``LEFT → RIGHT``. The first line defines the prefix key.
    """
    entries = []
    prefix = None
    first = True
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if first:
            first = False
            if _ARROW not in line:
                continue
            left, right = line.split(_ARROW, 1)
            left, right = left.strip(), right.strip()
            if left.startswith("PREFIX"):
                alternatives = [a.strip() for a in right.split(" / ") if a.strip()]
                if not alternatives:
                    continue
                prefix = normalize_combo(alternatives[0])
                entries.append(_entry(app, [prefix], "Prefix key", "print"))
                continue
        if _ARROW not in line:
            continue
        left, right = line.split(_ARROW, 1)
        left, right = left.strip(), right.strip()
        alternatives = [a.strip() for a in left.split(" / ") if a.strip()]
        for alt in alternatives:
            if prefix is not None and alt.startswith("PREFIX + "):
                rest = alt[len("PREFIX + "):].strip()
                chords = [prefix, _cased_chord(rest) if app in CASE_SENSITIVE_PRINT else normalize_combo(rest)]
            else:
                chords = [normalize_combo(alt)]
            entries.append(_entry(app, chords, right, "print"))
    return entries


_GHOSTTY_TRIGGER_PREFIXES = ("global:", "all:", "unconsumed:", "performable:")


def _readable_action(action: str) -> str:
    """Make a Ghostty action readable: underscores to spaces, params in ()."""
    name, sep, params = action.partition(":")
    words = name.replace("_", " ")
    if words:
        words = words[0].upper() + words[1:]
    if sep:
        return f"{words} ({params.replace(',', ', ')})"
    return words


def parse_ghostty(text: str) -> list:
    """Parse the output of ``ghostty +list-keybinds``."""
    entries = []
    seen: set = set()
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line.startswith("keybind = "):
            continue
        rest = line[len("keybind = "):]
        # Split at the first '=' whose left side is not empty. The trigger
        # itself may be '=': if the trigger part ends with '+' and the rest
        # starts with '=', that '=' belongs to the trigger ("ctrl+==...").
        index = rest.find("=")
        while index != -1 and index == 0:
            index = rest.find("=", index + 1)
        if index <= 0:
            continue
        trigger = rest[:index]
        action = rest[index + 1:]
        if trigger.endswith("+") and action.startswith("="):
            trigger = trigger + "="
            action = action[1:]
        if not trigger or not action:
            continue
        # Strip stacked trigger prefixes.
        changed = True
        while changed:
            changed = False
            for prefix in _GHOSTTY_TRIGGER_PREFIXES:
                if trigger.lower().startswith(prefix):
                    trigger = trigger[len(prefix):]
                    changed = True
        if not trigger:
            continue
        # A trigger with '>' is a sequence.
        if ">" in trigger:
            parts = [p.strip() for p in trigger.split(">") if p.strip()]
            if not parts:
                continue
            chords = [normalize_combo(p) for p in parts]
        else:
            chords = [normalize_combo(trigger)]
        readable = _readable_action(action)
        dedupe = (tuple(chords), action)
        if dedupe in seen:
            continue
        seen.add(dedupe)
        entries.append(_entry("ghostty", chords, readable, "ghostty"))
    return entries


# --- Omarchy menu (JSONC) ---------------------------------------------------


def strip_jsonc(text: str) -> str:
    """Remove ``//`` comments (outside strings only; a ``//`` inside a string
    such as a URL stays) and trailing commas before ``}`` or ``]``, so
    ``json.loads`` works on the result."""
    out: list = []
    in_string = False
    escaped = False
    index = 0
    length = len(text)
    while index < length:
        ch = text[index]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            index += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            index += 1
        elif ch == "/" and index + 1 < length and text[index + 1] == "/":
            while index < length and text[index] != "\n":
                index += 1  # drop up to (not including) the newline
        elif ch == ",":
            follow = index + 1
            while follow < length and text[follow] in " \t\r\n":
                follow += 1
            if follow < length and text[follow] in "}]":
                index += 1  # trailing comma: drop it
            else:
                out.append(ch)
                index += 1
        else:
            out.append(ch)
            index += 1
    return "".join(out)


_MENU_SKIP_FIRST_SEGMENTS = {"install", "remove", "apps"}
_MENU_SEPARATOR = " › "  # U+203A surrounded by spaces


def parse_menu(items: dict, open_combo: str = "SUPER + SPACE") -> list:
    """Turn the parsed Omarchy menu (id -> item) into keymap entries.

    One entry per row that does something (an ``action`` or a ``target``);
    submenus and the long install./remove./apps. lists are skipped. The
    action is the label path from the top to the row, joined with
    " › ", e.g. "System › Screensaver". Duplicate paths keep the first.
    """
    entries: list = []
    seen_paths: set = set()

    def label_of(menu_id: str) -> str:
        item = items.get(menu_id)
        if isinstance(item, dict) and item.get("label"):
            return str(item["label"])
        # A missing ancestor: its last id segment, capitalized.
        return menu_id.rsplit(".", 1)[-1].capitalize()

    for menu_id, item in (items or {}).items():
        if not isinstance(item, dict):
            continue
        if not item.get("action") and not item.get("target"):
            continue  # a submenu, not a row
        segments = menu_id.split(".")
        if segments[0] in _MENU_SKIP_FIRST_SEGMENTS:
            continue
        labels = [label_of(".".join(segments[:depth]))
                  for depth in range(1, len(segments) + 1)]
        path = _MENU_SEPARATOR.join(labels)
        if path in seen_paths:
            continue
        seen_paths.add(path)
        entries.append({
            "app": "omarchy-menu",
            "chords": [open_combo],
            "combo": open_combo,
            "action": path,
            "category": "Menu",
            "source": "menu",
            "consumes": False,
            "collisions": [],
            "menu_id": menu_id,
        })
    return entries


def load_app_file(path) -> tuple:
    """Load one curated app file.

    Returns ``(app, {"name": ..., "match": ...}, entries)``.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    app = data["app"]
    meta = {"name": data.get("name", app), "match": data.get("match", {})}
    entries = []
    for binding in data.get("bindings", []):
        combo = binding["combo"]
        action = binding["action"]
        if " > " in combo:
            chords = [normalize_combo(part.strip())
                      for part in combo.split(" > ")]
        else:
            chords = [normalize_combo(combo)]
        category = binding.get("category")
        entries.append(_entry(app, chords, action, "curated",
                              category=category))
    return app, meta, entries


# --- Collisions --------------------------------------------------------------

BUILTIN_APPS = {
    "omarchy": {"name": "Omarchy", "match": {"always": True}},
    "herdr": {"name": "Herdr", "match": {"process": ["herdr"]}},
    "tmux": {"name": "tmux", "match": {"process": ["tmux"]}},
    "ghostty": {"name": "Ghostty",
                "match": {"class": ["^com\\.mitchellh\\.ghostty$"]}},
}
_BUILTIN_ORDER = ("omarchy", "herdr", "tmux", "ghostty")


# Apps that run inside each other in a terminal, outermost first. Apps in the same layer are alternatives.
TERMINAL_LAYERS = [("ghostty",), ("herdr", "tmux"), ("claude-code",)]
GHOSTTY_PASS_THROUGH = ("csi ", "text ", "esc ", "end search")


def find_collisions(entries: list, apps: dict | None = None) -> None:
    """Fill each entry's ``collisions`` list, in place.

    ``apps`` is the apps table from the output (id -> {"name": ...}); it is
    used to look up app names for the messages. Menu entries never take a
    key, so they are ignored.
    """
    # Menu entries share one combo (the menu open key); that is no clash.
    entries = [e for e in entries if e.get("source") != "menu"]
    names = {app_id: (meta or {}).get("name", app_id)
             for app_id, meta in (apps or {}).items()}

    def app_name(app_id: str) -> str:
        return names.get(app_id, app_id)

    hyprland = [e for e in entries if e["source"] == "hyprland"]

    # Rule 1: two Hyprland entries with the same combo, both consuming.
    by_combo: dict = {}
    for entry in hyprland:
        if entry["consumes"]:
            by_combo.setdefault(entry["combo"], []).append(entry)
    for group in by_combo.values():
        for i, first in enumerate(group):
            for second in group[i + 1:]:
                first["collisions"].append({
                    "id": second["id"],
                    "reason": f"Same key as: {second['action']} (Omarchy)",
                })
                second["collisions"].append({
                    "id": first["id"],
                    "reason": f"Same key as: {first['action']} (Omarchy)",
                })

    # Rule 2: an app entry against a Hyprland entry on its first chord.
    consuming_hypr = [e for e in hyprland if e["consumes"]]
    for hypr in consuming_hypr:
        for entry in entries:
            if entry is hypr or entry["source"] == "hyprland":
                continue
            if not entry["chords"]:
                continue
            if len(entry["chords"]) != 1 and entry["action"] != "Prefix key":
                continue
            if entry["chords"][0] != hypr["combo"]:
                continue
            entry["collisions"].append({
                "id": hypr["id"],
                "reason": f"Hyprland takes this key first: {hypr['action']}",
            })
            hypr["collisions"].append({
                "id": entry["id"],
                "reason": f"Also {app_name(entry['app'])}: {entry['action']}",
            })

    # Rule 4: terminal layers. Keys reach the terminal first, then the multiplexer inside it, then the
    # program inside that (Claude Code). A key bound by an outer layer never reaches an inner one.
    # Ghostty actions that forward a sequence to the program (csi/text/esc) and the search-only
    # end_search do not hide anything.
    layer_of = {app: depth for depth, apps_at in enumerate(TERMINAL_LAYERS) for app in apps_at}
    def hides(outer: dict) -> bool:
        return outer["consumes"] and not outer["action"].lower().startswith(GHOSTTY_PASS_THROUGH)
    single = [e for e in entries if e["app"] in layer_of and e["chords"]
              and (len(e["chords"]) == 1 or e["action"] == "Prefix key")]
    for outer in single:
        if not hides(outer):
            continue
        for inner in entries:
            if inner["app"] not in layer_of or layer_of[inner["app"]] <= layer_of[outer["app"]]:
                continue
            if not inner["chords"] or inner["chords"][0] != outer["combo"]:
                continue
            inner["collisions"].append({
                "id": outer["id"],
                "reason": f"{app_name(outer['app'])} takes this key first: {outer['action']}",
            })
            outer["collisions"].append({
                "id": inner["id"],
                "reason": f"Also {app_name(inner['app'])}: {inner['action']}",
            })

    # Rule 3: two entries of the same non-omarchy app, same combo,
    # different action.
    by_app: dict = {}
    for entry in entries:
        if entry["app"] == "omarchy":
            continue
        by_app.setdefault((entry["app"], entry["combo"]), []).append(entry)
    for group in by_app.values():
        for i, first in enumerate(group):
            for second in group[i + 1:]:
                if first["action"] == second["action"]:
                    continue
                name = app_name(first["app"])
                first["collisions"].append({
                    "id": second["id"],
                    "reason": f"Same key as: {second['action']} ({name})",
                })
                second["collisions"].append({
                    "id": first["id"],
                    "reason": f"Same key as: {first['action']} ({name})",
                })


# --- Build and CLI ------------------------------------------------------------


def build_keymap(sources: dict) -> dict:
    """Build the keymap from a sources dict. Missing or None sources are
    skipped. Keys: ``hyprctl`` (list), ``herdr`` (str), ``tmux`` (str),
    ``ghostty`` (str), ``apps_dir`` (path of curated *.json files),
    ``menu`` (str, the default Omarchy menu JSONC), ``menu_user`` (str,
    the user's extension JSONC).
    """
    sources = sources or {}
    entries: list = []

    hyprctl = sources.get("hyprctl")
    if hyprctl:
        entries.extend(parse_hyprctl(hyprctl))
    herdr = sources.get("herdr")
    if herdr:
        entries.extend(parse_print(herdr, "herdr"))
    tmux = sources.get("tmux")
    if tmux:
        entries.extend(parse_print(tmux, "tmux"))
    ghostty = sources.get("ghostty")
    if ghostty:
        entries.extend(parse_ghostty(ghostty))

    curated: list = []
    apps_dir = sources.get("apps_dir")
    if apps_dir:
        directory = Path(apps_dir)
        if directory.is_dir():
            for path in sorted(directory.glob("*.json")):
                curated.append(load_app_file(path))
    for _app_id, _meta, app_entries in curated:
        entries.extend(app_entries)

    # Omarchy menu: the user's items override or add to the default by id,
    # then the merged tree becomes entries. They come after everything else
    # (they get the highest ids).
    menu_items: dict = {}
    for key, source_name in (("menu", "menu"), ("menu_user", "menu_user")):
        text = sources.get(key)
        if not text:
            continue
        try:
            menu_items.update(json.loads(strip_jsonc(text)))
        except json.JSONDecodeError as error:
            _warn(source_name, f"bad JSONC: {error}")
    entries.extend(parse_menu(menu_items))

    present = {entry["app"] for entry in entries}
    apps: dict = {}
    for app_id in _BUILTIN_ORDER:
        if app_id in present:
            apps[app_id] = dict(BUILTIN_APPS[app_id])
    for app_id, meta, _app_entries in curated:
        if app_id in present:
            apps[app_id] = meta
    if "omarchy-menu" in present:
        apps["omarchy-menu"] = {"name": "Omarchy menu",
                                "match": {"always": True}}

    for number, entry in enumerate(entries, 1):
        entry["id"] = number

    find_collisions(entries, apps)

    generated = (datetime.now(timezone.utc)
                 .isoformat(timespec="seconds").replace("+00:00", "Z"))
    return {"version": 1, "generated": generated, "apps": apps,
            "entries": entries}


def combos_text(keymap: dict) -> str:
    """Sorted, de-duplicated combos of every entry (and its first chord),
    one per line, ending with a newline. The Lua usage logger only records
    combos listed here."""
    combos = set()
    for entry in keymap.get("entries", []):
        if entry.get("source") == "menu":
            continue  # menu paths take no key the Lua logger could see
        combo = entry.get("combo")
        if combo:
            combos.add(combo)
        chords = entry.get("chords") or []
        if chords:
            combos.add(chords[0])
    return "".join(combo + "\n" for combo in sorted(combos))


def _warn(source: str, reason: str) -> None:
    print(f"warning: {source} skipped: {reason}", file=sys.stderr)


def _run_command(command: list, source: str):
    """Run one source command with a 10 s timeout. Returns stdout or None."""
    try:
        completed = subprocess.run(command, capture_output=True, text=True,
                                   timeout=10)
    except FileNotFoundError:
        _warn(source, "command not found")
        return None
    except subprocess.TimeoutExpired:
        _warn(source, "timed out after 10 s")
        return None
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        reason = detail.splitlines()[0] if detail else f"exit {completed.returncode}"
        _warn(source, reason)
        return None
    return completed.stdout


def _load_fixtures(directory: Path) -> dict:
    return {
        "hyprctl": json.loads(
            (directory / "hyprctl_binds.json").read_text(encoding="utf-8")),
        "herdr": (directory / "herdr_print.txt").read_text(encoding="utf-8"),
        "tmux": (directory / "tmux_print.txt").read_text(encoding="utf-8"),
        "ghostty": (directory / "ghostty_keybinds.txt").read_text(encoding="utf-8"),
    }


def main(argv=None) -> int:
    package_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        prog="hotkeys.collect",
        description="Collect every keyboard shortcut into keymap.json.",
    )
    parser.add_argument("--out",
                        default=str(Path.home() / ".cache" / "rob-hotkeys" / "keymap.json"),
                        help="output path (default: %(default)s)")
    parser.add_argument("--apps-dir",
                        default=str(package_root / "apps"),
                        help="directory of curated app *.json files (default: %(default)s)")
    parser.add_argument("--fixtures", default=None,
                        help="read the fixture files in DIR instead of running commands")
    args = parser.parse_args(argv)

    if args.fixtures:
        sources = _load_fixtures(Path(args.fixtures))
        menu_fixture = Path(args.fixtures) / "omarchy_menu.jsonc"
        if menu_fixture.exists():
            sources["menu"] = menu_fixture.read_text(encoding="utf-8")
    else:
        sources = {
            "apps_dir": Path(args.apps_dir),
        }
        omarchy_path = Path(os.environ.get("OMARCHY_PATH",
                                           "/usr/share/omarchy"))
        menu_default = (omarchy_path / "default" / "omarchy"
                        / "omarchy-menu.jsonc")
        try:
            sources["menu"] = menu_default.read_text(encoding="utf-8")
        except OSError as error:
            _warn("menu", str(error))
        menu_user = Path.home() / ".config" / "omarchy" / "extensions" / "omarchy-menu.jsonc"
        if menu_user.exists():
            try:
                sources["menu_user"] = menu_user.read_text(encoding="utf-8")
            except OSError as error:
                _warn("menu_user", str(error))
        hyprctl_out = _run_command(["hyprctl", "binds", "-j"], "hyprctl")
        if hyprctl_out is not None:
            try:
                sources["hyprctl"] = json.loads(hyprctl_out)
            except json.JSONDecodeError as error:
                _warn("hyprctl", f"bad JSON: {error}")
        sources["herdr"] = _run_command(
            ["omarchy", "menu", "herdr", "keybindings", "--print"], "herdr")
        sources["tmux"] = _run_command(
            ["omarchy", "menu", "tmux", "keybindings", "--print"], "tmux")
        sources["ghostty"] = _run_command(["ghostty", "+list-keybinds"], "ghostty")

    keymap = build_keymap(sources)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(keymap, indent=1) + "\n", encoding="utf-8")
    (out_path.parent / "combos.txt").write_text(combos_text(keymap),
                                                encoding="utf-8")

    if not args.fixtures:
        (out_path.parent / "keys.txt").write_text(layout_text(xkb_keymap()),
                                                  encoding="utf-8")

    counts = {app_id: sum(1 for e in keymap["entries"] if e["app"] == app_id)
              for app_id in keymap["apps"]}
    per_app = ", ".join(f"{app_id}={count}" for app_id, count in counts.items())
    collided = sum(1 for e in keymap["entries"] if e["collisions"])
    print(f"{len(keymap['entries'])} entries ({per_app}), "
          f"{collided} with collisions -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())