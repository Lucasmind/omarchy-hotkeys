"""Tests for tools/check_curated.py (SPEC-curated.md). No real commands:
every check() call gets a fake run."""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hotkeys import collect  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "check_curated", ROOT / "tools" / "check_curated.py")
check_curated = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_curated)

version_of = check_curated.version_of
major_minor = check_curated.major_minor
check = check_curated.check
main = check_curated.main

TODAY = date(2026, 12, 26)


def chrome_app(checked="2026-12-26", checked_version="159.0.8154.107"):
    return {
        "app": "chrome",
        "name": "Chrome",
        "freshness": {
            "checked": checked,
            "version_cmd": ["google-chrome-stable", "--version"],
            "checked_version": checked_version,
            "docs": "https://support.google.com/chrome/answer/157179",
        },
    }


def fake_run(output=None):
    """A run() stand-in that always returns *output* (or None)."""
    def run(cmd):
        return output
    return run


class TestVersionOf(unittest.TestCase):
    def test_chrome_output(self):
        self.assertEqual(version_of("Google Chrome 159.0.8154.107 "),
                         "159.0.8154.107")

    def test_claude_output(self):
        self.assertEqual(version_of("2.1.349 (Claude Code)"), "2.1.349")

    def test_no_match(self):
        self.assertIsNone(version_of("Claude Code"))
        self.assertIsNone(version_of(""))


class TestMajorMinor(unittest.TestCase):
    def test_chrome(self):
        self.assertEqual(major_minor("159.0.8154.107"), (159, 0))

    def test_single_number(self):
        self.assertEqual(major_minor("7"), (7, 0))


class TestCheck(unittest.TestCase):
    def test_89_days_is_fine(self):
        app = chrome_app(checked="2026-09-28")  # exactly 89 days before
        self.assertEqual(check(app, TODAY, fake_run(None)), [])

    def test_90_days_is_a_reason(self):
        app = chrome_app(checked="2026-09-27")  # exactly 90 days before
        self.assertEqual(check(app, TODAY, fake_run(None)),
                         ["Chrome: last checked 90 days ago"])

    def test_same_major_minor_new_patch_is_fine(self):
        app = chrome_app()
        self.assertEqual(
            check(app, TODAY,
                  fake_run("Google Chrome 159.0.8154.200")), [])

    def test_minor_change_is_a_reason(self):
        app = chrome_app()
        self.assertEqual(
            check(app, TODAY,
                  fake_run("Google Chrome 159.2.8154.200")),
            ["Chrome: version 159.0.8154.107 -> 159.2.8154.200"])

    def test_failing_command_gives_no_version_reason(self):
        app = chrome_app(checked="2026-12-01")
        self.assertEqual(check(app, TODAY, fake_run(None)), [])

    def test_missing_freshness_block(self):
        self.assertEqual(
            check({"app": "chrome", "name": "Chrome"}, TODAY, fake_run(None)),
            ["Chrome: no freshness info"])


class TestCli(unittest.TestCase):
    def write(self, directory, name, data):
        (Path(directory) / name).write_text(json.dumps(data),
                                            encoding="utf-8")

    def run_main(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = main(argv)
        return status, out.getvalue()

    def test_exit_1_when_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write(tmp, "chrome.json", chrome_app(checked="2020-01-01"))
            status, out = self.run_main(["--apps-dir", tmp])
        self.assertEqual(status, 1)
        self.assertIn("Chrome: last checked", out)
        self.assertNotIn("up to date", out)

    def test_exit_0_when_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Fresh check date, and "true" outputs nothing -> no version
            # check possible, no notification path involved.
            app = chrome_app(checked=TODAY.isoformat())
            app["freshness"]["version_cmd"] = ["true"]
            self.write(tmp, "chrome.json", app)
            status, out = self.run_main(["--apps-dir", tmp])
        self.assertEqual(status, 0)
        self.assertIn("Curated keymaps are up to date.", out)


class TestAppFiles(unittest.TestCase):
    def test_both_files_still_load(self):
        for name in ("chrome.json", "claude-code.json"):
            with self.subTest(name):
                app, meta, entries = collect.load_app_file(
                    ROOT / "apps" / name)
                self.assertTrue(app)
                self.assertTrue(meta["name"])
                self.assertTrue(entries)
                data = json.loads((ROOT / "apps" / name).read_text())
                self.assertIn("freshness", data)


if __name__ == "__main__":
    unittest.main()