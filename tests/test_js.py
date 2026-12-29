"""Runs the JavaScript helper tests (tests/js/) with `node --test` from the project root."""
import os, shutil, subprocess, unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
HAS_NODE = shutil.which("node") is not None

@unittest.skipUnless(HAS_NODE, "node is not on PATH")
class JsTestsTest(unittest.TestCase):
    def test_node_tests_pass(self):
        proc = subprocess.run(["node", "--test", "tests/js/"], cwd=ROOT,
                              capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            self.fail("node --test failed (exit {}):\n{}\n{}".format(
                proc.returncode, proc.stdout, proc.stderr))

if __name__ == "__main__":
    unittest.main()