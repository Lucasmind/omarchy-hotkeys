"""The installer's config edits, and the Lua that runs inside Hyprland."""

import importlib.util
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("hypr_config", ROOT / "install" / "hypr_config.py")
hypr_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hypr_config)

BLOCK = (ROOT / "install" / "hypr-bindings.lua").read_text(encoding="utf-8")
MAIN = '-- mine\nlocal x = 1\n\nrequire("default.hypr.omarchy")\nrequire("bindings")\n'
BINDS = 'o.bind("SUPER + B", "Browser", "x")\n\n-- last line\n'
OLD_RECORD = ('-- rob.hotkeys: record what each bind does (pass-through; see the file)\n'
              'pcall(dofile, os.getenv("HOME") .. "/.config/hypr/hotkeys-bindrecord.lua")\n\n')
OLD_HOLD = ('\n-- rob.hotkeys: hold Super for the cheat sheet; double-tap Super for search.\n'
            'function rob_hotkeys_call(name)\nend\n'
            'o.bind_hold("Super_L", "x", function() end,\n  "y", function() end, { non_consuming = true })\n')
OLD_SHIFT = '-- Shift (while Super is held) is handled in hotkeys-usage.lua.\n'
OLD_USAGE = ('\n-- rob.hotkeys: count which shortcuts get used (only known shortcuts are ever written; see the file)\n'
             'dofile(os.getenv("HOME") .. "/.config/hypr/hotkeys-usage.lua")\n')


class HyprConfigTest(unittest.TestCase):
    def test_add_then_remove_gives_the_same_files(self):
        self.assertEqual(hypr_config.strip(hypr_config.add_record(MAIN)), MAIN)
        self.assertEqual(hypr_config.strip(hypr_config.add_binds(BINDS, BLOCK)), BINDS)

    def test_adding_twice_changes_nothing(self):
        once = hypr_config.add_record(MAIN)
        self.assertEqual(hypr_config.add_record(once), once)
        once = hypr_config.add_binds(BINDS, BLOCK)
        self.assertEqual(hypr_config.add_binds(once, BLOCK), once)

    def test_the_usage_file_is_really_loaded(self):
        # The old installer looked for the file name, found it in a comment, and never added the line.
        code = [line for line in hypr_config.add_binds(BINDS, BLOCK).splitlines()
                if "hotkeys-usage.lua" in line and not line.lstrip().startswith("--")]
        self.assertEqual(len(code), 1)
        self.assertIn("dofile", code[0])

    def test_lines_from_older_installers_are_replaced(self):
        main = MAIN.replace("require(\"default", OLD_RECORD + "require(\"default")
        self.assertEqual(hypr_config.strip(main), MAIN)
        for old in (OLD_HOLD, OLD_HOLD + OLD_SHIFT, OLD_HOLD + OLD_SHIFT + OLD_USAGE, OLD_HOLD + OLD_USAGE):
            self.assertEqual(hypr_config.strip(BINDS + old), BINDS)
            self.assertEqual(hypr_config.strip(BINDS + old + "-- after\n"), BINDS + "-- after\n")

    def test_recorder_comes_before_omarchys_defaults(self):
        text = hypr_config.add_record(MAIN)
        self.assertLess(text.index("bindrecord"), text.index(hypr_config.ANCHOR))
        self.assertIsNone(hypr_config.add_record("-- no defaults here\n"))

    def run_main(self, home, argv, errors):
        """main() with a fake hyprctl; ``errors`` are the answers to configerrors, in turn."""
        errors = iter(errors)
        with mock.patch.object(hypr_config.Path, "home", return_value=home), \
             mock.patch.object(hypr_config, "config_errors", lambda: next(errors)), \
             mock.patch.object(hypr_config.subprocess, "run"), \
             mock.patch.object(hypr_config.time, "sleep"), mock.patch("builtins.print"):
            return hypr_config.main(argv)

    def test_files_are_backed_up_and_put_back_on_an_error(self):
        with TemporaryDirectory() as tmp:
            hypr = Path(tmp) / ".config" / "hypr"
            hypr.mkdir(parents=True)
            (hypr / "hyprland.lua").write_text(MAIN)
            (hypr / "real.lua").write_text(BINDS)
            (hypr / "bindings.lua").symlink_to("real.lua")
            self.assertEqual(self.run_main(Path(tmp), ["add"], ["", "line 3: bad"]), 1)
            self.assertEqual((hypr / "hyprland.lua").read_text(), MAIN)
            self.assertEqual((hypr / "real.lua").read_text(), BINDS)
            # An error that was there before is not ours.
            self.assertEqual(self.run_main(Path(tmp), ["add"], ["old", "old"]), 0)
            self.assertTrue((hypr / "bindings.lua").is_symlink())
            self.assertIn("rob.hotkeys", (hypr / "real.lua").read_text())
            self.assertEqual(next(hypr.glob("real.lua.bak.*")).read_text(), BINDS)
            self.assertEqual(self.run_main(Path(tmp), ["remove"], ["", ""]), 0)
            self.assertEqual((hypr / "real.lua").read_text(), BINDS)


class ScriptsTest(unittest.TestCase):
    def test_shell_syntax(self):
        for name in ("install.sh", "uninstall.sh"):
            subprocess.run(["bash", "-n", str(ROOT / "install" / name)], check=True)

    def test_uninstall_refuses_unknown_options(self):
        done = subprocess.run([str(ROOT / "install" / "uninstall.sh"), "--help"],
                              capture_output=True, text=True, env={**os.environ, "HOME": "/nonexistent"})
        self.assertEqual(done.returncode, 2)
        self.assertIn("--purge", done.stdout)

    @unittest.skipUnless(shutil.which("lua") or shutil.which("luajit"), "no Lua on PATH")
    def test_lua_inside_hyprland(self):
        with TemporaryDirectory() as home:
            for folder in (".cache/rob-hotkeys", ".local/state/rob-hotkeys", ".config/rob-hotkeys"):
                (Path(home) / folder).mkdir(parents=True)
            done = subprocess.run([shutil.which("lua") or shutil.which("luajit"),
                                   str(ROOT / "tests" / "usage_test.lua"), str(ROOT)],
                                  capture_output=True, text=True, env={**os.environ, "HOME": home})
            self.assertEqual(done.stdout.strip(), "ok", done.stderr)
            self.assertFalse((Path(home) / ".local/state/rob-hotkeys/lua-errors.log").exists())


if __name__ == "__main__":
    unittest.main()
