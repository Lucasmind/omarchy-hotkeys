"""Tests for hotkeys.usage (SPEC-phase4.md). No network."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hotkeys.usage import (  # noqa: E402
    UsageStore,
    attribute,
    count,
    main,
    parse_log,
    usage_bonus,
)


# --- A tiny keymap for unit tests --------------------------------------------------


def usage_keymap():
    def entry(id, app, combo, action, consumes=True):
        return {"id": id, "app": app, "chords": [combo], "combo": combo,
                "action": action, "category": "Apps & menus",
                "source": "test", "consumes": consumes, "collisions": []}

    return {
        "version": 1,
        "generated": "2026-12-26T00:00:00Z",
        "apps": {
            "omarchy": {"name": "Omarchy", "match": {"always": True}},
            "ghostty": {"name": "Ghostty",
                        "match": {"class": ["^com\\.mitchellh\\.ghostty$"]}},
            "herdr": {"name": "Herdr", "match": {"process": ["herdr"]}},
            "claude-code": {"name": "Claude Code",
                            "match": {"process": ["claude"]}},
            "chrome": {"name": "Chrome",
                       "match": {"class": ["^google-chrome$", "^chrome-.*"]}},
        },
        "entries": [
            entry(1, "omarchy", "SUPER + RETURN", "Terminal"),
            entry(2, "chrome", "SUPER + RETURN", "Chrome thing"),
            entry(3, "ghostty", "CTRL + SHIFT + T", "New tab"),
            entry(4, "herdr", "CTRL + SHIFT + T", "herdr tab"),
            entry(5, "herdr", "ALT + P", "herdr model"),
            entry(6, "claude-code", "ALT + P", "claude model"),
            entry(7, "chrome", "SUPER + T", "New tab in chrome"),
            entry(8, "omarchy", "SUPER + E", "Emojis", consumes=False),
        ],
    }


# --- parse_log ----------------------------------------------------------------------


class TestParseLog(unittest.TestCase):
    def test_good_line(self):
        self.assertEqual(
            parse_log(["1798312345\tcom.mitchellh.ghostty\tCTRL + SPACE then X\n"]),
            [(1798312345, "com.mitchellh.ghostty", "CTRL + SPACE then X")])

    def test_empty_class(self):
        self.assertEqual(
            parse_log(["1798312346\t\tSUPER + RETURN\n"]),
            [(1798312346, "", "SUPER + RETURN")])

    def test_bad_time_skipped(self):
        self.assertEqual(parse_log(["abc\t\tSUPER + RETURN\n"]), [])
        self.assertEqual(parse_log(["\t\tSUPER + RETURN\n"]), [])

    def test_too_few_fields_skipped(self):
        self.assertEqual(parse_log(["1798312345\tSUPER + RETURN\n"]), [])
        self.assertEqual(parse_log(["\n", ""]), [])

    def test_extra_fields_ignored(self):
        self.assertEqual(
            parse_log(["1\tcls\tcombo\textra\tmore\n"]),
            [(1, "cls", "combo")])

    def test_line_without_newline(self):
        self.assertEqual(parse_log(["5\t\tALT + P"]), [(5, "", "ALT + P")])


# --- attribute ------------------------------------------------------------------------


class TestAttribute(unittest.TestCase):
    def setUp(self):
        self.keymap = usage_keymap()

    def test_omarchy_consuming_wins_over_app(self):
        # SUPER + RETURN is bound by omarchy (consuming) and chrome.
        self.assertEqual(attribute(self.keymap, "google-chrome", "SUPER + RETURN"), 1)
        self.assertEqual(attribute(self.keymap, "", "SUPER + RETURN"), 1)

    def test_class_match_picks_the_app(self):
        # SUPER + T is only bound by chrome; the class matches chrome.
        self.assertEqual(attribute(self.keymap, "google-chrome", "SUPER + T"), 7)
        self.assertEqual(attribute(self.keymap, "chrome-abc", "SUPER + T"), 7)

    def test_terminal_layer_walk(self):
        # ghostty class window, key bound by ghostty and herdr: the terminal
        # (outermost layer) gets the credit.
        self.assertEqual(
            attribute(self.keymap, "com.mitchellh.ghostty", "CTRL + SHIFT + T"), 3)
        # Key bound only by herdr and claude-code: herdr is the first layer
        # that has one.
        self.assertEqual(
            attribute(self.keymap, "com.mitchellh.ghostty", "ALT + P"), 5)

    def test_no_candidate_is_none(self):
        self.assertIsNone(attribute(self.keymap, "google-chrome", "SUPER + Q"))

    def test_no_match_is_none(self):
        # SUPER + T matches no app for a firefox window, and there is no
        # non-consuming omarchy entry for it.
        self.assertIsNone(attribute(self.keymap, "org.mozilla.firefox", "SUPER + T"))

    def test_non_consuming_omarchy_is_last_resort(self):
        # SUPER + E is only a non-consuming omarchy bind: it takes whatever
        # is left.
        self.assertEqual(attribute(self.keymap, "org.mozilla.firefox", "SUPER + E"), 8)
        self.assertEqual(attribute(self.keymap, "google-chrome", "SUPER + E"), 8)


# --- count --------------------------------------------------------------------------


class TestCount(unittest.TestCase):
    def setUp(self):
        self.keymap = usage_keymap()
        # herdr and claude-code match by process only, so an ALT + P key in
        # a terminal window credits herdr (first layer that has one).
        self.records = [
            (100, "com.mitchellh.ghostty", "CTRL + SHIFT + T"),
            (200, "com.mitchellh.ghostty", "ALT + P"),
            (300, "com.mitchellh.ghostty", "ALT + P"),
        ]

    def test_count_all(self):
        self.assertEqual(count(self.keymap, self.records), {3: 1, 5: 2})

    def test_count_since(self):
        self.assertEqual(count(self.keymap, self.records, since=200), {5: 2})
        self.assertEqual(count(self.keymap, self.records, since=300), {5: 1})
        self.assertEqual(count(self.keymap, self.records, since=400), {})

    def test_unattributed_dropped(self):
        self.assertEqual(count(self.keymap, [(100, "", "SUPER + Q")]), {})


# --- usage_bonus ------------------------------------------------------------------------


class TestUsageBonus(unittest.TestCase):
    def test_edges(self):
        self.assertEqual(usage_bonus(0), 0)
        self.assertEqual(usage_bonus(1), 1)
        self.assertEqual(usage_bonus(9), 1)
        self.assertEqual(usage_bonus(10), 2)
        self.assertEqual(usage_bonus(1000), 2)


# --- UsageStore -------------------------------------------------------------------------


class TestUsageStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = Path(self.tmp.name) / "usage.log"
        self.store = UsageStore(str(self.log), usage_keymap())

    def append(self, text):
        with open(self.log, "a", encoding="utf-8") as handle:
            handle.write(text)

    def test_incremental_refresh(self):
        self.append("100\tcom.mitchellh.ghostty\tCTRL + SHIFT + T\n"
                    "101\tcom.mitchellh.ghostty\tALT + P\n")
        self.store.refresh()
        self.assertEqual(self.store.counts(), {3: 1, 5: 1})
        self.assertEqual(self.store.total(), 2)
        self.assertEqual(self.store.since(), 100)
        self.append("102\tcom.mitchellh.ghostty\tALT + P\n")
        self.store.refresh()
        self.assertEqual(self.store.counts(), {3: 1, 5: 2})
        self.assertEqual(self.store.total(), 3)
        # A refresh with nothing new changes nothing.
        self.store.refresh()
        self.assertEqual(self.store.total(), 3)

    def test_partial_last_line_left_for_next_refresh(self):
        self.append("100\tcom.mitchellh.ghostty\tALT + P\n101\tcom.mitchellh.ghostty\tALT +")
        self.store.refresh()
        self.assertEqual(self.store.counts(), {5: 1})
        self.assertEqual(self.store.total(), 1)
        self.append(" P\n")
        self.store.refresh()
        self.assertEqual(self.store.counts(), {5: 2})
        self.assertEqual(self.store.total(), 2)
        self.assertEqual(self.store.since(), 100)

    def test_truncation_resets(self):
        self.append("100\tcom.mitchellh.ghostty\tALT + P\n"
                    "101\tcom.mitchellh.ghostty\tALT + P\n")
        self.store.refresh()
        self.assertEqual(self.store.total(), 2)
        self.log.write_text("200\tcom.mitchellh.ghostty\tALT + P\n", encoding="utf-8")
        self.store.refresh()
        self.assertEqual(self.store.counts(), {5: 1})
        self.assertEqual(self.store.total(), 1)
        self.assertEqual(self.store.since(), 200)

    def test_missing_file_means_no_counts(self):
        self.store.refresh()
        self.assertEqual(self.store.counts(), {})
        self.assertEqual(self.store.total(), 0)
        self.assertIsNone(self.store.since())
        self.append("100\tcom.mitchellh.ghostty\tALT + P\n")
        self.store.refresh()
        self.assertEqual(self.store.counts(), {5: 1})

    def test_unattributed_records_not_counted(self):
        self.append("100\t\tSUPER + Q\n")
        self.store.refresh()
        self.assertEqual(self.store.counts(), {})
        self.assertEqual(self.store.total(), 0)
        self.assertIsNone(self.store.since())

    def test_set_keymap_recounts(self):
        self.append("100\tcom.mitchellh.ghostty\tCTRL + SHIFT + T\n")
        self.store.refresh()
        self.assertEqual(self.store.counts(), {3: 1})
        # A rebuilt keymap where only herdr has the combo: id 3 is gone,
        # the record now credits id 4.
        new_keymap = usage_keymap()
        new_keymap["entries"] = [e for e in new_keymap["entries"]
                                 if e["id"] != 3]
        self.store.set_keymap(new_keymap)
        self.assertEqual(self.store.counts(), {4: 1})
        self.assertEqual(self.store.total(), 1)


# --- CLI ----------------------------------------------------------------------------------


class TestMain(unittest.TestCase):
    def test_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "usage.log"
            log.write_text("100\tcom.mitchellh.ghostty\tCTRL + SHIFT + T\n",
                           encoding="utf-8")
            keymap_path = Path(tmp) / "keymap.json"
            keymap_path.write_text(json.dumps(usage_keymap()), encoding="utf-8")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = main(["--log", str(log), "--keymap", str(keymap_path),
                             "--top", "5"])
            self.assertEqual(code, 0)
            text = stdout.getvalue()
            self.assertIn("Most used (1 uses since ", text)
            self.assertIn("CTRL + SHIFT + T", text)
            self.assertIn("(Ghostty)", text)
            # SUPER + RETURN (id 1, used once? no) and SUPER + E are unused.
            self.assertIn("Never used: ", text)
            self.assertIn("Omarchy Super shortcuts", text)
            self.assertIn("SUPER + E", text)
            self.assertIn("Emojis", text)


if __name__ == "__main__":
    unittest.main()