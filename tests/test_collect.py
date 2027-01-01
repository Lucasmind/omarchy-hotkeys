"""Tests for hotkeys.collect (SPEC-phase1.md)."""

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hotkeys import collect  # noqa: E402
from hotkeys.collect import (  # noqa: E402
    build_keymap,
    categorize,
    combo_from_modmask,
    combos_text,
    find_collisions,
    load_app_file,
    main,
    normalize_combo,
    parse_ghostty,
    parse_hyprctl,
    parse_menu,
    parse_print,
    strip_jsonc,
)

FIXTURES = ROOT / "tests" / "fixtures"

ENTRY_KEYS = {"app", "chords", "combo", "action", "category", "source",
              "consumes", "collisions", "id"}


def load_fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_entry(id, app="herdr", chords=("CTRL + T",), action="Test",
               source="print", consumes=True, category=None):
    combo = " then ".join(chords)
    return {
        "app": app,
        "chords": list(chords),
        "combo": combo,
        "action": action,
        "category": category or categorize(action),
        "source": source,
        "consumes": consumes,
        "collisions": [],
        "id": id,
    }


class TestNormalizeCombo(unittest.TestCase):
    def test_spec_examples(self):
        self.assertEqual(normalize_combo("SUPER SHIFT + 3"), "SUPER + SHIFT + 3")
        self.assertEqual(normalize_combo("ctrl+shift+,"), "CTRL + SHIFT + COMMA")
        self.assertEqual(normalize_combo("alt + enter"), "ALT + RETURN")
        self.assertEqual(normalize_combo("Shift+Super+t"), "SUPER + SHIFT + T")
        self.assertEqual(normalize_combo("XF86AudioRaiseVolume"),
                         "XF86AUDIORAISEVOLUME")

    def test_separator_styles(self):
        self.assertEqual(normalize_combo("super+shift+3"), "SUPER + SHIFT + 3")
        self.assertEqual(normalize_combo("Ctrl+Shift+T"), "CTRL + SHIFT + T")
        self.assertEqual(normalize_combo("CTRL  SPACE"), "CTRL + SPACE")

    def test_modifier_aliases(self):
        for alias in ("WIN", "META", "MOD4", "LOGO", "CMD", "SUPER"):
            self.assertEqual(normalize_combo(f"{alias} + a"), "SUPER + A")
        for alias in ("CTRL", "CONTROL"):
            self.assertEqual(normalize_combo(f"{alias} + a"), "CTRL + A")
        for alias in ("ALT", "MOD1", "OPTION"):
            self.assertEqual(normalize_combo(f"{alias} + a"), "ALT + A")

    def test_modifiers_never_repeat_and_are_ordered(self):
        self.assertEqual(normalize_combo("SUPER + SUPER + SHIFT + a"),
                         "SUPER + SHIFT + A")
        self.assertEqual(normalize_combo("shift+ctrl+alt+super+a"),
                         "SUPER + CTRL + ALT + SHIFT + A")

    def test_key_aliases(self):
        self.assertEqual(normalize_combo("enter"), "RETURN")
        self.assertEqual(normalize_combo("esc"), "ESCAPE")
        self.assertEqual(normalize_combo("del"), "DELETE")
        self.assertEqual(normalize_combo("pgup"), "PAGE_UP")
        self.assertEqual(normalize_combo("prior"), "PAGE_UP")
        self.assertEqual(normalize_combo("pgdn"), "PAGE_DOWN")
        self.assertEqual(normalize_combo("next"), "PAGE_DOWN")

    def test_mouse_buttons(self):
        self.assertEqual(normalize_combo("LEFT MOUSE BUTTON"), "MOUSE:272")
        self.assertEqual(normalize_combo("RIGHT MOUSE BUTTON"), "MOUSE:273")
        self.assertEqual(normalize_combo("mouse:272"), "MOUSE:272")

    def test_punctuation(self):
        expected = {
            ",": "COMMA", ".": "PERIOD", "/": "SLASH", ";": "SEMICOLON",
            "'": "APOSTROPHE", "[": "BRACKETLEFT", "]": "BRACKETRIGHT",
            "-": "MINUS", "=": "EQUAL", "`": "GRAVE", "\\": "BACKSLASH",
        }
        for char, name in expected.items():
            self.assertEqual(normalize_combo(f"ctrl + {char}"), f"CTRL + {name}")

    def test_plus_key(self):
        self.assertEqual(normalize_combo("ctrl++"), "CTRL + PLUS")
        self.assertEqual(normalize_combo("CTRL + PLUS"), "CTRL + PLUS")

    def test_plain_key(self):
        self.assertEqual(normalize_combo("Print"), "PRINT")
        self.assertEqual(normalize_combo("F5"), "F5")

    def test_errors(self):
        with self.assertRaises(ValueError):
            normalize_combo("")
        with self.assertRaises(ValueError):
            normalize_combo("   ")
        with self.assertRaises(ValueError):
            normalize_combo("SUPER + SHIFT")  # modifiers only, no key


class TestComboFromModmask(unittest.TestCase):
    def test_spec_examples(self):
        self.assertEqual(combo_from_modmask(65, "3"), "SUPER + SHIFT + 3")
        self.assertEqual(combo_from_modmask(0, "Print"), "PRINT")

    def test_individual_bits(self):
        self.assertEqual(combo_from_modmask(1, "a"), "SHIFT + A")
        self.assertEqual(combo_from_modmask(4, "tab"), "CTRL + TAB")
        self.assertEqual(combo_from_modmask(8, "up"), "ALT + UP")
        self.assertEqual(combo_from_modmask(64, "delete"), "SUPER + DELETE")

    def test_other_bits_ignored(self):
        self.assertEqual(combo_from_modmask(1 + 2 + 16 + 64, "3"),
                         "SUPER + SHIFT + 3")

    def test_key_alias_applied(self):
        self.assertEqual(combo_from_modmask(4, "enter"), "CTRL + RETURN")

    def test_empty_key_raises(self):
        with self.assertRaises(ValueError):
            combo_from_modmask(64, "")


class TestCategorize(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(categorize("Switch to workspace 1"), "Workspaces")
        self.assertEqual(categorize("Toggle fullscreen"), "Windows")
        self.assertEqual(categorize("Move window left"), "Windows")
        self.assertEqual(categorize("Float current window"), "Windows")
        self.assertEqual(categorize("Take screenshot"), "Capture")
        self.assertEqual(categorize("Screen record"), "Capture")
        self.assertEqual(categorize("Color picker"), "Capture")
        self.assertEqual(categorize("Volume up"), "Media")
        self.assertEqual(categorize("Mute microphone"), "Media")
        self.assertEqual(categorize("Play/pause"), "Media")
        self.assertEqual(categorize("Lock screen"), "System")
        self.assertEqual(categorize("Suspend"), "System")
        self.assertEqual(categorize("Dismiss last notification"), "System")
        self.assertEqual(categorize("New tab"), "Apps & menus")
        self.assertEqual(categorize("Omarchy menu"), "Apps & menus")

    def test_first_matching_rule_wins(self):
        # "workspace" (rule 1) beats "move"/"window" (rule 2).
        self.assertEqual(categorize("Move window to workspace 2"), "Workspaces")

    def test_case_insensitive(self):
        self.assertEqual(categorize("WORKSPACE THING"), "Workspaces")


class TestParseHyprctl(unittest.TestCase):
    def bind(self, **over):
        base = {
            "modmask": 0, "key": "T", "release": False,
            "non_consuming": False, "description": "Do thing",
            "dispatcher": "HL.Dispatcher(global)", "arg": "",
        }
        base.update(over)
        return base

    def test_action_and_defaults(self):
        entries = parse_hyprctl([self.bind(description="Volume up")])
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["app"], "omarchy")
        self.assertEqual(entry["source"], "hyprland")
        self.assertEqual(entry["chords"], ["T"])
        self.assertEqual(entry["combo"], "T")
        self.assertEqual(entry["action"], "Volume up")
        self.assertEqual(entry["category"], "Media")
        self.assertTrue(entry["consumes"])
        self.assertEqual(entry["collisions"], [])

    def test_action_fallback_without_description(self):
        entries = parse_hyprctl([
            self.bind(description="", dispatcher="HL.Dispatcher(exec_cmd)",
                      arg="441")])
        self.assertEqual(entries[0]["action"], "HL.Dispatcher(exec_cmd) 441")

    def test_switch_binds_skipped(self):
        entries = parse_hyprctl([self.bind(key="switch:on:Lid Switch")])
        self.assertEqual(entries, [])

    def test_non_consuming(self):
        entries = parse_hyprctl([self.bind(non_consuming=True)])
        self.assertFalse(entries[0]["consumes"])

    def test_mouse_key(self):
        entries = parse_hyprctl([self.bind(key="mouse:272")])
        self.assertEqual(entries[0]["chords"], ["MOUSE:272"])

    def test_release_skipped_when_counterpart_exists(self):
        entries = parse_hyprctl([
            self.bind(key="Alt_R", modmask=8, description="Start"),
            self.bind(key="Alt_R", modmask=8, release=True,
                      description="Stop"),
        ])
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["action"], "Start")

    def test_release_kept_without_counterpart(self):
        entries = parse_hyprctl([
            self.bind(key="Alt_R", modmask=8, release=True,
                      description="Stop"),
        ])
        self.assertEqual(len(entries), 1)

    def test_input_order_kept(self):
        entries = parse_hyprctl([
            self.bind(key="A", description="First"),
            self.bind(key="B", description="Second"),
            self.bind(key="C", description="Third"),
        ])
        self.assertEqual([e["action"] for e in entries],
                         ["First", "Second", "Third"])

    def test_empty_key_skipped(self):
        entries = parse_hyprctl([self.bind(key="")])
        self.assertEqual(entries, [])

    def test_fixture(self):
        binds = json.loads(load_fixture("hyprctl_binds.json"))
        entries = parse_hyprctl(binds)
        self.assertTrue(entries)
        for entry in entries:
            self.assertEqual(entry["app"], "omarchy")
            self.assertEqual(entry["source"], "hyprland")
            self.assertFalse(entry["action"].startswith("switch:"))
            self.assertTrue(all(e["chords"] for e in entries))
        # The push-to-talk release half is dropped.
        self.assertNotIn("Stop dictation (push-to-talk)",
                         [e["action"] for e in entries])
        self.assertIn("Start dictation (push-to-talk)",
                      [e["action"] for e in entries])


class TestParsePrint(unittest.TestCase):
    def test_prefix_line(self):
        entries = parse_print("PREFIX                           → CTRL + SPACE\n"
                              "PREFIX + P                       → Help\n",
                              "herdr")
        self.assertEqual(entries[0]["chords"], ["CTRL + SPACE"])
        self.assertEqual(entries[0]["action"], "Prefix key")
        self.assertEqual(entries[0]["app"], "herdr")
        self.assertEqual(entries[0]["source"], "print")
        self.assertTrue(entries[0]["consumes"])

    def test_prefix_alternatives_use_first(self):
        entries = parse_print("PREFIX → CTRL + SPACE / CTRL + B\n", "tmux")
        self.assertEqual(entries[0]["chords"], ["CTRL + SPACE"])

    def test_spec_example_previous_workspace(self):
        entries = parse_print(
            "PREFIX                           → CTRL + SPACE\n"
            "PREFIX + SHIFT + P / ALT + UP    → Previous workspace\n",
            "herdr")
        previous = [e for e in entries if e["action"] == "Previous workspace"]
        self.assertEqual(len(previous), 2)
        self.assertEqual(previous[0]["chords"], ["CTRL + SPACE", "SHIFT + P"])
        self.assertEqual(previous[0]["combo"],
                         "CTRL + SPACE then SHIFT + P")
        self.assertEqual(previous[1]["chords"], ["ALT + UP"])

    def test_blank_lines_ignored(self):
        entries = parse_print("PREFIX → CTRL + SPACE\n\n\nPREFIX + C → Tab\n",
                              "herdr")
        self.assertEqual(len(entries), 2)

    def test_plain_alternative(self):
        entries = parse_print("PREFIX → CTRL + SPACE\n"
                              "CTRL + V → Remote image paste\n", "herdr")
        self.assertEqual(entries[1]["chords"], ["CTRL + V"])
        self.assertEqual(entries[1]["action"], "Remote image paste")

    def test_four_alternatives(self):
        entries = parse_print(
            "PREFIX → CTRL + SPACE\n"
            "PREFIX + CTRL + LEFT / PREFIX + CTRL + DOWN → Resize mode\n",
            "herdr")
        resize = [e for e in entries if e["action"] == "Resize mode"]
        self.assertEqual(len(resize), 2)
        self.assertEqual(resize[0]["chords"], ["CTRL + SPACE", "CTRL + LEFT"])
        self.assertEqual(resize[1]["chords"], ["CTRL + SPACE", "CTRL + DOWN"])

    def test_hyprland_style_keys(self):
        entries = parse_print("PREFIX → CTRL + SPACE\n"
                              "PREFIX + ; → Last pane\n", "herdr")
        self.assertEqual(entries[1]["chords"], ["CTRL + SPACE", "SEMICOLON"])

    def test_fixture_herdr(self):
        entries = parse_print(load_fixture("herdr_print.txt"), "herdr")
        self.assertEqual(entries[0]["action"], "Prefix key")
        self.assertEqual(entries[0]["chords"], ["CTRL + SPACE"])
        self.assertTrue(all(e["source"] == "print" for e in entries))
        self.assertTrue(all(e["app"] == "herdr" for e in entries))
        self.assertTrue(all(e["action"] for e in entries))

    def test_fixture_tmux(self):
        entries = parse_print(load_fixture("tmux_print.txt"), "tmux")
        self.assertEqual(entries[0]["chords"], ["CTRL + SPACE"])
        self.assertTrue(all(e["app"] == "tmux" for e in entries))


class TestParseGhostty(unittest.TestCase):
    def test_simple(self):
        entries = parse_ghostty("keybind = ctrl+shift+t=new_tab\n")
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["app"], "ghostty")
        self.assertEqual(entry["source"], "ghostty")
        self.assertEqual(entry["chords"], ["CTRL + SHIFT + T"])
        self.assertEqual(entry["action"], "New tab")
        self.assertEqual(entry["category"], "Apps & menus")
        self.assertTrue(entry["consumes"])

    def test_action_rendering(self):
        entries = parse_ghostty(
            "keybind = copy=copy_to_clipboard\n"
            "keybind = ctrl+alt+arrow_left=goto_split:left\n"
            "keybind = shift+arrow_left=adjust_selection:left\n")
        self.assertEqual(entries[0]["action"], "Copy to clipboard")
        self.assertEqual(entries[1]["action"], "Goto split (left)")
        self.assertEqual(entries[2]["action"], "Adjust selection (left)")

    def test_equals_trigger(self):
        entries = parse_ghostty("keybind = ctrl+==increase_font_size:1\n")
        self.assertEqual(entries[0]["chords"], ["CTRL + EQUAL"])
        self.assertEqual(entries[0]["action"], "Increase font size (1)")

    def test_plus_trigger(self):
        entries = parse_ghostty("keybind = ctrl++=increase_font_size:1\n")
        self.assertEqual(entries[0]["chords"], ["CTRL + PLUS"])

    def test_comma_trigger(self):
        entries = parse_ghostty("keybind = ctrl+shift+,=reload_config\n")
        self.assertEqual(entries[0]["chords"], ["CTRL + SHIFT + COMMA"])
        self.assertEqual(entries[0]["action"], "Reload config")

    def test_trigger_prefixes_stripped(self):
        entries = parse_ghostty(
            "keybind = global:ctrl+shift+j=write_screen_file:copy,plain\n"
            "keybind = all:unconsumed:performable:ctrl+a=start_search\n")
        self.assertEqual(entries[0]["chords"], ["CTRL + SHIFT + J"])
        self.assertEqual(entries[1]["chords"], ["CTRL + A"])

    def test_sequence(self):
        entries = parse_ghostty("keybind = ctrl+a > ctrl+b=do_thing\n")
        self.assertEqual(entries[0]["chords"], ["CTRL + A", "CTRL + B"])
        self.assertEqual(entries[0]["combo"], "CTRL + A then CTRL + B")

    def test_exact_duplicates_skipped(self):
        entries = parse_ghostty(
            "keybind = ctrl+shift+t=new_tab\n"
            "keybind = ctrl+shift+t=new_tab\n")
        self.assertEqual(len(entries), 1)

    def test_non_identical_duplicates_kept(self):
        entries = parse_ghostty(
            "keybind = alt+digit_1=goto_tab:1\n"
            "keybind = alt+1=goto_tab:1\n")
        self.assertEqual(len(entries), 2)

    def test_fixture(self):
        entries = parse_ghostty(load_fixture("ghostty_keybinds.txt"))
        self.assertTrue(entries)
        self.assertTrue(all(e["app"] == "ghostty" for e in entries))
        self.assertTrue(all(e["source"] == "ghostty" for e in entries))
        self.assertTrue(all(e["action"] for e in entries))
        combos = [e["chords"] for e in entries]
        self.assertIn(["CTRL + EQUAL"], combos)
        self.assertIn(["CTRL + PLUS"], combos)
        # No two entries share both trigger and action.
        pairs = [(tuple(c), e["action"]) for c, e in zip(combos, entries)]
        self.assertEqual(len(pairs), len(set(pairs)))


class TestLoadAppFile(unittest.TestCase):
    def test_load(self):
        data = {
            "app": "chrome", "name": "Google Chrome",
            "match": {"class": ["^google-chrome$"]},
            "bindings": [
                {"combo": "Ctrl+T", "action": "New tab"},
                {"combo": "Ctrl+K > Ctrl+S", "action": "Example sequence"},
                {"combo": "Ctrl+Shift+N", "action": "Incognito",
                 "category": "Windows"},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chrome.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            app, meta, entries = load_app_file(path)
        self.assertEqual(app, "chrome")
        self.assertEqual(meta, {"name": "Google Chrome",
                                "match": {"class": ["^google-chrome$"]}})
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0]["chords"], ["CTRL + T"])
        self.assertEqual(entries[0]["source"], "curated")
        self.assertEqual(entries[0]["category"], "Apps & menus")
        self.assertTrue(entries[0]["consumes"])
        self.assertEqual(entries[1]["chords"], ["CTRL + K", "CTRL + S"])
        self.assertEqual(entries[1]["combo"], "CTRL + K then CTRL + S")
        self.assertEqual(entries[2]["category"], "Windows")


def hypr_entry(id, combo, action, consumes=True, app="omarchy"):
    return make_entry(id, app=app, chords=(combo,), action=action,
                      source="hyprland", consumes=consumes)


class TestFindCollisions(unittest.TestCase):
    def apps_table(self):
        return {
            "omarchy": {"name": "Omarchy"},
            "herdr": {"name": "Herdr"},
            "tmux": {"name": "tmux"},
            "chrome": {"name": "Google Chrome"},
        }

    def test_rule1_same_hyprland_combo(self):
        a = hypr_entry(1, "SUPER + W", "Close window")
        b = hypr_entry(2, "SUPER + W", "Something else")
        find_collisions([a, b], self.apps_table())
        self.assertEqual(a["collisions"],
                         [{"id": 2, "reason": "Same key as: Something else (Omarchy)"}])
        self.assertEqual(b["collisions"],
                         [{"id": 1, "reason": "Same key as: Close window (Omarchy)"}])

    def test_rule1_requires_consumes(self):
        a = hypr_entry(1, "SUPER + W", "Close window")
        b = hypr_entry(2, "SUPER + W", "Other", consumes=False)
        find_collisions([a, b], self.apps_table())
        self.assertEqual(a["collisions"], [])
        self.assertEqual(b["collisions"], [])

    def test_rule1_no_self_pair(self):
        a = hypr_entry(1, "SUPER + W", "Close window")
        find_collisions([a], self.apps_table())
        self.assertEqual(a["collisions"], [])

    def test_rule2_app_vs_hyprland(self):
        h = hypr_entry(1, "CTRL + SPACE", "Herdr menu")
        app = make_entry(2, app="herdr", chords=("CTRL + SPACE",),
                         action="Prefix key")
        find_collisions([app, h], self.apps_table())
        self.assertEqual(app["collisions"],
                         [{"id": 1, "reason": "Hyprland takes this key first: Herdr menu"}])
        self.assertEqual(h["collisions"],
                         [{"id": 2, "reason": "Also Herdr: Prefix key"}])

    def test_rule2_prefix_key_sequence_counts_on_first_chord(self):
        h = hypr_entry(1, "SUPER + X", "Omarchy menu")
        seq = make_entry(2, chords=("SUPER + X", "SUPER + Y"),
                         action="Prefix key")
        find_collisions([seq, h], self.apps_table())
        self.assertEqual(seq["collisions"],
                         [{"id": 1, "reason": "Hyprland takes this key first: Omarchy menu"}])
        self.assertEqual(h["collisions"],
                         [{"id": 2, "reason": "Also Herdr: Prefix key"}])

    def test_rule2_sequence_with_plain_action_does_not_count(self):
        h = hypr_entry(1, "SUPER + X", "Omarchy menu")
        seq = make_entry(2, chords=("SUPER + X", "SUPER + Y"),
                         action="Open thing")
        find_collisions([seq, h], self.apps_table())
        self.assertEqual(seq["collisions"], [])
        self.assertEqual(h["collisions"], [])

    def test_rule2_ignores_non_consuming_hyprland(self):
        h = hypr_entry(1, "CTRL + SPACE", "Menu", consumes=False)
        app = make_entry(2, chords=("CTRL + SPACE",), action="Prefix key")
        find_collisions([app, h], self.apps_table())
        self.assertEqual(app["collisions"], [])
        self.assertEqual(h["collisions"], [])

    def test_rule3_same_app_same_combo_different_action(self):
        a = make_entry(1, app="chrome", chords=("CTRL + T",),
                       action="New tab", source="curated")
        b = make_entry(2, app="chrome", chords=("CTRL + T",),
                       action="Clone tab", source="curated")
        find_collisions([a, b], self.apps_table())
        self.assertEqual(a["collisions"],
                         [{"id": 2, "reason": "Same key as: Clone tab (Google Chrome)"}])
        self.assertEqual(b["collisions"],
                         [{"id": 1, "reason": "Same key as: New tab (Google Chrome)"}])

    def test_rule3_same_action_no_collision(self):
        a = make_entry(1, app="herdr", chords=("ALT + UP",),
                       action="Previous workspace")
        b = make_entry(2, app="herdr", chords=("ALT + UP",),
                       action="Previous workspace")
        find_collisions([a, b], self.apps_table())
        self.assertEqual(a["collisions"], [])
        self.assertEqual(b["collisions"], [])

    def test_rule3_skips_omarchy(self):
        a = hypr_entry(1, "SUPER + Q", "One")
        b = hypr_entry(2, "SUPER + Q", "Two")
        # Rule 1 already covers this; rule 3 must not add omarchy pairs.
        find_collisions([a, b], self.apps_table())
        self.assertEqual(len(a["collisions"]), 1)
        self.assertEqual(len(b["collisions"]), 1)


def fixture_sources():
    return {
        "hyprctl": json.loads(load_fixture("hyprctl_binds.json")),
        "herdr": load_fixture("herdr_print.txt"),
        "tmux": load_fixture("tmux_print.txt"),
        "ghostty": load_fixture("ghostty_keybinds.txt"),
        "apps_dir": None,
    }


class TestBuildKeymap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keymap = build_keymap(fixture_sources())

    def test_shape(self):
        self.assertEqual(self.keymap["version"], 1)
        self.assertRegex(self.keymap["generated"], r"\d{4}-\d{2}-\d{2}T")
        self.assertTrue(self.keymap["generated"].endswith("Z")
                        or "+" in self.keymap["generated"])

    def test_entry_keys_and_ids(self):
        entries = self.keymap["entries"]
        self.assertTrue(entries)
        for number, entry in enumerate(entries, 1):
            self.assertEqual(set(entry), ENTRY_KEYS)
            self.assertEqual(entry["id"], number)
            self.assertEqual(entry["combo"], " then ".join(entry["chords"]))
            self.assertIsInstance(entry["collisions"], list)

    def test_source_order(self):
        order = {"omarchy": 0, "herdr": 1, "tmux": 2, "ghostty": 3}
        sources_seen = []
        for entry in self.keymap["entries"]:
            position = order[entry["app"]]
            if not sources_seen or sources_seen[-1] != position:
                self.assertNotIn(position, sources_seen[:-1])
                sources_seen.append(position)
        self.assertEqual(sources_seen, [0, 1, 2, 3])

    def test_apps_table(self):
        apps = self.keymap["apps"]
        self.assertEqual(set(apps), {"omarchy", "herdr", "tmux", "ghostty"})
        self.assertEqual(apps["omarchy"],
                         {"name": "Omarchy", "match": {"always": True}})
        self.assertEqual(apps["herdr"],
                         {"name": "Herdr", "match": {"process": ["herdr"]}})
        self.assertEqual(apps["tmux"],
                         {"name": "tmux", "match": {"process": ["tmux"]}})
        self.assertEqual(apps["ghostty"],
                         {"name": "Ghostty",
                          "match": {"class": ["^com\\.mitchellh\\.ghostty$"]}})

    def test_entries_match_parsers(self):
        sources = fixture_sources()
        expected = (len(parse_hyprctl(sources["hyprctl"]))
                    + len(parse_print(sources["herdr"], "herdr"))
                    + len(parse_print(sources["tmux"], "tmux"))
                    + len(parse_ghostty(sources["ghostty"])))
        self.assertEqual(len(self.keymap["entries"]), expected)

    def test_categories_from_categorize(self):
        for entry in self.keymap["entries"]:
            if entry["source"] != "curated":
                self.assertEqual(entry["category"], categorize(entry["action"]))

    def test_collisions_found(self):
        entries = self.keymap["entries"]
        # Shared Hyprland keys (ALT + TAB) are merged by parse_hyprctl, not flagged.
        reason_texts = [c["reason"] for e in entries for c in e["collisions"]]
        self.assertFalse(any(r.endswith("(Omarchy)") for r in reason_texts))
        alt_tab = [e for e in entries if e["app"] == "omarchy" and e["combo"] == "ALT + TAB"]
        self.assertEqual(len(alt_tab), 1)
        self.assertIn(" + ", alt_tab[0]["action"])
        # Rule 3: same-app duplicates from the print sources.
        # tmux C (Shift+C) and c are different keys now; same-app clashes may or may not exist.
        # The fixtures' only CTRL + SPACE Hyprland bind is non_consuming,
        # so rule 2 must not fire for the herdr/tmux prefixes.
        for app_id in ("herdr", "tmux"):
            prefix = next(e for e in entries
                          if e["app"] == app_id and e["action"] == "Prefix key")
            self.assertEqual(prefix["collisions"], [])
        # Every collision reference points at an existing, different entry
        # and is mirrored on the other side.
        by_id = {e["id"]: e for e in entries}
        for entry in entries:
            for collision in entry["collisions"]:
                self.assertIn(collision["id"], by_id)
                self.assertNotEqual(collision["id"], entry["id"])
                other = by_id[collision["id"]]
                self.assertIn(entry["id"], [c["id"] for c in other["collisions"]])

    def test_missing_sources_skipped(self):
        keymap = build_keymap({"hyprctl": None, "herdr": None})
        self.assertEqual(keymap["entries"], [])
        self.assertEqual(keymap["apps"], {})
        keymap = build_keymap({})
        self.assertEqual(keymap["entries"], [])

    def test_curated_source_included(self):
        with tempfile.TemporaryDirectory() as tmp:
            apps_dir = Path(tmp)
            (apps_dir / "chrome.json").write_text(json.dumps({
                "app": "chrome", "name": "Google Chrome",
                "match": {"class": ["^google-chrome$"]},
                "bindings": [{"combo": "Ctrl+T", "action": "New tab"}],
            }), encoding="utf-8")
            sources = fixture_sources()
            sources["apps_dir"] = apps_dir
            keymap = build_keymap(sources)
        self.assertIn("chrome", keymap["apps"])
        self.assertEqual(keymap["apps"]["chrome"]["name"], "Google Chrome")
        last = keymap["entries"][-1]
        self.assertEqual(last["app"], "chrome")
        self.assertEqual(last["source"], "curated")
        self.assertEqual(last["id"], len(keymap["entries"]))


class TestMain(unittest.TestCase):
    def test_fixture_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "keymap.json"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = main(["--fixtures", str(FIXTURES),
                             "--apps-dir", str(ROOT / "apps"),
                             "--out", str(out)])
            self.assertEqual(code, 0)
            self.assertTrue(out.exists())
            keymap = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(keymap["version"], 1)
            self.assertTrue(keymap["entries"])
            line = stdout.getvalue().strip()
            self.assertIn("entries (", line)
            self.assertIn("with collisions ->", line)
            self.assertTrue(line.endswith(str(out)))
            self.assertEqual(line.split()[0], str(len(keymap["entries"])))
            for app_id in keymap["apps"]:
                self.assertIn(f"{app_id}=", line)
            # combos.txt is written next to --out for the Lua usage logger.
            combos_file = out.parent / "combos.txt"
            self.assertTrue(combos_file.exists())
            text = combos_file.read_text(encoding="utf-8")
            self.assertTrue(text.endswith("\n"))
            self.assertIn("CTRL + SPACE", text)
            self.assertEqual(text.split("\n")[:-1], sorted(set(text.split("\n")[:-1])))


class TestCombosText(unittest.TestCase):
    def test_small_keymap(self):
        keymap = {"entries": [
            make_entry(1, chords=("CTRL + SPACE", "CTRL + T"),
                       action="Prefix key"),
            make_entry(2, app="ghostty", chords=("CTRL + SHIFT + T",),
                       action="New tab", source="ghostty"),
            make_entry(3, chords=("CTRL + SPACE",), action="Prefix key",
                       app="tmux"),
        ]}
        # Sorted, de-duplicated, one per line, trailing newline. Entry 1
        # contributes its full combo and both chords.
        self.assertEqual(combos_text(keymap),
                         "CTRL + SHIFT + T\nCTRL + SPACE\n"
                         "CTRL + SPACE then CTRL + T\n")

    def test_empty_keymap(self):
        self.assertEqual(combos_text({"entries": []}), "")


class TestLayout(unittest.TestCase):
    def test_keys_are_named_by_the_layout(self):
        from hotkeys.collect import layout_text
        text = """
            <AD06>               = 29;
            <AE12>               = 21;
            <SPCE>               = 65;
            key <AD06>               {\t[               z,               Z,       leftarrow ] };
            key <AE12>               {
                type= "FOUR_LEVEL",
                symbols[1]= [      dead_acute,      dead_grave ]
            };
            key <SPCE>               {\t[           space ] };"""
        self.assertEqual(layout_text(text), "13\tDEAD_ACUTE\n21\tZ\n")
        self.assertEqual(layout_text(""), "")

    def test_no_xkbcli_is_fine(self):
        from hotkeys.collect import xkb_keymap
        def missing(*args, **kwargs):
            raise FileNotFoundError
        self.assertEqual(xkb_keymap(run=missing), "")


if __name__ == "__main__":
    unittest.main()

class TestTerminalLayers(unittest.TestCase):
    """Rule 4 (added in review): an outer terminal layer hides the key from apps inside it."""

    def test_outer_layer_takes_key(self):
        from hotkeys import collect
        km = collect.build_keymap({
            "ghostty": "keybind = alt+1=goto_tab:1\nkeybind = alt+shift+enter=csi:13;4u\n",
            "tmux": "PREFIX → CTRL + SPACE\nALT + 1 → Switch to window 1\nALT + SHIFT + RETURN → Split\n",
        })
        tmux = {e["combo"]: e for e in km["entries"] if e["app"] == "tmux"}
        self.assertEqual(tmux["ALT + 1"]["collisions"][0]["reason"], "Ghostty takes this key first: Goto tab (1)")
        # csi: forwards the key to the program, so nothing is hidden.
        self.assertEqual(tmux["ALT + SHIFT + RETURN"]["collisions"], [])


class TestStripJsonc(unittest.TestCase):
    def test_comment_lines(self):
        text = '{\n  // a whole-line comment\n  "a": 1\n}'
        self.assertEqual(json.loads(strip_jsonc(text)), {"a": 1})

    def test_end_of_line_comment(self):
        text = '{\n  "a": 1, // trailing comment\n  "b": 2\n}'
        self.assertEqual(json.loads(strip_jsonc(text)), {"a": 1, "b": 2})

    def test_comment_inside_string_kept(self):
        text = '{"a": "https://wiki.hypr.land/"}'
        self.assertEqual(json.loads(strip_jsonc(text))["a"],
                         "https://wiki.hypr.land/")

    def test_trailing_commas(self):
        text = '{"a": [1, 2,], "b": {"c": 3,},}'
        self.assertEqual(json.loads(strip_jsonc(text)),
                         {"a": [1, 2], "b": {"c": 3}})

    def test_fixture_parses(self):
        items = json.loads(strip_jsonc(load_fixture("omarchy_menu.jsonc")))
        self.assertIn("system.screensaver", items)


class TestParseMenu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = json.loads(strip_jsonc(load_fixture("omarchy_menu.jsonc")))
        cls.entries = parse_menu(cls.items)
        cls.by_menu_id = {e["menu_id"]: e for e in cls.entries}

    def test_screensaver_entry(self):
        entry = self.by_menu_id["system.screensaver"]
        self.assertEqual(entry["action"], "System › Screensaver")
        self.assertEqual(entry["app"], "omarchy-menu")
        self.assertEqual(entry["chords"], ["SUPER + SPACE"])
        self.assertEqual(entry["combo"], "SUPER + SPACE")
        self.assertEqual(entry["category"], "Menu")
        self.assertEqual(entry["source"], "menu")
        self.assertFalse(entry["consumes"])
        self.assertEqual(entry["collisions"], [])

    def test_open_combo_parameter(self):
        entries = parse_menu({"a.b": {"label": "B", "action": "x"}},
                             open_combo="CTRL + M")
        self.assertEqual(entries[0]["chords"], ["CTRL + M"])
        self.assertEqual(entries[0]["combo"], "CTRL + M")

    def test_no_install_remove_apps_ids(self):
        for entry in self.entries:
            self.assertNotIn(entry["menu_id"].split(".")[0],
                             {"install", "remove", "apps"})
        # The apps row has an action but is still skipped.
        self.assertNotIn("apps", self.by_menu_id)

    def test_submenu_without_action_is_not_an_entry(self):
        # "system" and "appearance" have no action or target.
        self.assertNotIn("system", self.by_menu_id)
        self.assertNotIn("appearance", self.by_menu_id)
        # A child with only a provider (no action, no target) is a submenu.
        self.assertNotIn("system.snapshots", self.by_menu_id)

    def test_target_counts_as_action(self):
        entries = parse_menu({"a": {"label": "A", "target": "https://x.example"}})
        self.assertEqual(entries[0]["action"], "A")
        self.assertEqual(entries[0]["menu_id"], "a")

    def test_deep_label_path(self):
        self.assertEqual(
            self.by_menu_id["trigger.capture.screenshot"]["action"],
            "Trigger › Capture › Screenshot")
        self.assertEqual(
            self.by_menu_id["appearance.branding.screensaver.text"]["action"],
            "Appearance › Branding › Screensaver › Edit Text")

    def test_missing_ancestor_label_capitalized(self):
        items = {"x": {"label": "X"}, "x.missing.deep": {"label": "Deep",
                                                          "action": "do"}}
        entries = parse_menu(items)
        self.assertEqual(entries[0]["action"], "X › Missing › Deep")

    def test_duplicate_paths_keep_first(self):
        items = {
            "a": {"label": "Panel"},
            "a.one": {"label": "One", "action": "first"},
            "b": {"label": "Panel"},
            "b.one": {"label": "One", "action": "second"},
        }
        entries = parse_menu(items)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["menu_id"], "a.one")
        self.assertEqual(entries[0]["action"], "Panel › One")

    def test_fixture_has_many_entries(self):
        self.assertGreater(len(self.entries), 100)


class TestBuildKeymapWithMenu(unittest.TestCase):
    def test_menu_and_menu_user(self):
        sources = fixture_sources()
        sources["menu"] = load_fixture("omarchy_menu.jsonc")
        sources["menu_user"] = (
            '{\n'
            '  // user edit\n'
            '  "system.screensaver": {"label": "My Screen Saver", '
            '"action": "my-screensaver"},\n'
            '  "system.thing": {"label": "My Thing", "action": "do-thing",},\n'
            '}\n'
        )
        keymap = build_keymap(sources)
        entries = keymap["entries"]
        menu_count = sum(1 for e in entries if e["source"] == "menu")
        self.assertGreater(menu_count, 0)
        # Menu entries come last, with the highest ids.
        self.assertTrue(all(e["source"] == "menu"
                            for e in entries[len(entries) - menu_count:]))
        self.assertEqual(entries[-1]["id"], len(entries))
        # The user's items override or add to the default by id.
        by_menu_id = {e["menu_id"]: e for e in entries
                      if e["source"] == "menu"}
        self.assertEqual(by_menu_id["system.screensaver"]["action"],
                         "System › My Screen Saver")
        self.assertEqual(by_menu_id["system.thing"]["action"],
                         "System › My Thing")
        # No menu entry has collisions.
        for entry in entries:
            if entry["source"] == "menu":
                self.assertEqual(entry["collisions"], [])
        # The apps table gains omarchy-menu.
        self.assertEqual(keymap["apps"]["omarchy-menu"],
                         {"name": "Omarchy menu", "match": {"always": True}})

    def test_no_menu_no_app(self):
        keymap = build_keymap(fixture_sources())
        self.assertNotIn("omarchy-menu", keymap["apps"])

    def test_combos_text_excludes_menu(self):
        keymap = build_keymap({"menu": load_fixture("omarchy_menu.jsonc")})
        self.assertTrue(keymap["entries"])
        self.assertEqual(combos_text(keymap), "")

    def test_bad_menu_jsonc_skipped(self):
        keymap = build_keymap({"menu": "{ not json at all"})
        self.assertEqual(keymap["entries"], [])


class TestMainWithMenu(unittest.TestCase):
    def test_fixture_run_includes_menu(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "keymap.json"
            with contextlib.redirect_stdout(io.StringIO()):
                code = main(["--fixtures", str(FIXTURES),
                             "--apps-dir", str(ROOT / "apps"),
                             "--out", str(out)])
            self.assertEqual(code, 0)
            keymap = json.loads(out.read_text(encoding="utf-8"))
            menu = [e for e in keymap["entries"]
                    if e["source"] == "menu"]
            self.assertGreater(len(menu), 100)
            # menu_id survives into the keymap (the plugin summons by id).
            self.assertEqual(
                next(e for e in menu if e["menu_id"] == "system.screensaver")
                ["action"], "System › Screensaver")
            # combos.txt has no menu combo.
            combos = (out.parent / "combos.txt").read_text(encoding="utf-8")
            self.assertNotIn("System ›", combos)
