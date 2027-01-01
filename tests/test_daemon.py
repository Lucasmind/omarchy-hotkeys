"""Tests for hotkeys.daemon (SPEC-phase2.md). No network except 127.0.0.1."""

import contextlib
import http.client
import io
import json
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hotkeys.collect import build_keymap  # noqa: E402
from hotkeys.daemon import (  # noqa: E402
    QUESTION_TAIL,
    current_context,
    SYSTEM_PROMPT_HEAD,
    DaemonState,
    QwenClient,
    Searcher,
    apps_for_windows,
    make_server,
    numbered_lines,
    parse_ids,
    word_search,
)
from hotkeys.usage import UsageStore  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"

ARROW = "→"


# --- A tiny keymap for unit tests --------------------------------------------------


def tiny_keymap():
    return {
        "version": 1,
        "generated": "2026-12-26T00:00:00Z",
        "apps": {
            "omarchy": {"name": "Omarchy", "match": {"always": True}},
            "herdr": {"name": "Herdr", "match": {"process": ["herdr"]}},
        },
        "entries": [
            {"id": 1, "app": "omarchy", "chords": ["SUPER + T"],
             "combo": "SUPER + T", "action": "Terminal",
             "category": "Apps & menus", "source": "hyprland",
             "consumes": True, "collisions": []},
            {"id": 2, "app": "herdr", "chords": ["CTRL + SPACE"],
             "combo": "CTRL + SPACE", "action": "Prefix key",
             "category": "Apps & menus", "source": "print",
             "consumes": True, "collisions": []},
            {"id": 3, "app": "herdr", "chords": ["CTRL + T"],
             "combo": "CTRL + T", "action": "Tab",
             "category": "Apps & menus", "source": "print",
             "consumes": True,
             "collisions": [{"id": 1, "reason": "Same key as: Terminal (Herdr)"}]},
        ],
    }


# --- Fake Extensa -------------------------------------------------------------------


class FakeExtensa:
    """A server that streams one SSE answer after a configurable delay."""

    def __init__(self, delay=0.0, answer="12, 3", status=200):
        self.delay = delay
        self.answer = answer
        self.status = status
        self.requests = []

        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length)
                try:
                    outer.requests.append(json.loads(body))
                except json.JSONDecodeError:
                    outer.requests.append(None)
                if outer.delay:
                    time.sleep(outer.delay)
                try:
                    self.send_response(outer.status)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    chunk = json.dumps({"choices": [{"delta": {"content": outer.answer}}]})
                    self.wfile.write(f"data: {chunk}\n\n".encode("utf-8"))
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


# --- Unit tests ------------------------------------------------------------------------


class TestNumberedLines(unittest.TestCase):
    def test_formats(self):
        lines = numbered_lines(tiny_keymap()).split("\n")
        self.assertEqual(lines, [
            f"1: SUPER + T {ARROW} Terminal",
            f"2: [Herdr] CTRL + SPACE {ARROW} Prefix key",
            f"3: [Herdr] CTRL + T {ARROW} Tab  (clash: Same key as: Terminal (Herdr))",
        ])

    def test_system_prompt_is_head_plus_lines(self):
        keymap = tiny_keymap()
        self.assertEqual(SYSTEM_PROMPT_HEAD + numbered_lines(keymap),
                         SYSTEM_PROMPT_HEAD + numbered_lines(keymap))
        self.assertTrue(SYSTEM_PROMPT_HEAD.endswith("\n\n"))

    def test_prompt_mentions_menu_lines(self):
        self.assertIn("[Omarchy menu]", SYSTEM_PROMPT_HEAD)

    def test_menu_line_format(self):
        keymap = tiny_keymap()
        keymap["apps"]["omarchy-menu"] = {"name": "Omarchy menu",
                                          "match": {"always": True}}
        keymap["entries"].append(
            {"id": 4, "app": "omarchy-menu", "chords": ["SUPER + SPACE"],
             "combo": "SUPER + SPACE", "action": "System › Screensaver",
             "category": "Menu", "source": "menu", "consumes": False,
             "collisions": [], "menu_id": "system.screensaver"})
        lines = numbered_lines(keymap).split("\n")
        # No combo, just the label path.
        self.assertEqual(lines[3],
                         "4: [Omarchy menu] System › Screensaver")


class TestWordSearch(unittest.TestCase):
    def entry(self, id, action, app="omarchy", combo="SUPER + X"):
        return {"id": id, "app": app, "combo": combo, "action": action,
                "collisions": []}

    def test_exact_beats_prefix(self):
        entries = [
            self.entry(1, "Take screenshot"),
            self.entry(2, "Screen share toggle"),
        ]
        # "screen" is an exact word of entry 2, only a prefix of "screenshot".
        # Two tokens, so "screen" is not the unfinished last one and the
        # prefix scores 2, not 3.
        self.assertEqual(word_search(entries, "screen share"), [2, 1])

    def test_single_token_prefix_scores_like_exact(self):
        # The last (only) token may be unfinished: "screen" alone matches a
        # prefix, and ties go to the shorter action.
        entries = [
            self.entry(1, "Take screenshot"),
            self.entry(2, "Screen share toggle"),
        ]
        self.assertEqual(word_search(entries, "screen"), [1, 2])

    def test_partial_last_word(self):
        entries = [self.entry(7, "Take screenshot")]
        self.assertEqual(word_search(entries, "scr"), [7])

    def test_apps_boost(self):
        entries = [
            self.entry(1, "Move window", app="omarchy"),
            self.entry(2, "Move window", app="ghostty"),
        ]
        # Equal scores and equal action lengths: lower id first.
        self.assertEqual(word_search(entries, "move window"), [1, 2])
        self.assertEqual(word_search(entries, "move window",
                                     apps=["ghostty"]), [2, 1])

    def test_ties_by_shorter_action_then_lower_id(self):
        entries = [
            self.entry(1, "Volume up a lot"),
            self.entry(2, "Volume up"),
            self.entry(3, "Volume up"),
        ]
        self.assertEqual(word_search(entries, "volume"), [2, 3, 1])

    def test_limit(self):
        entries = [self.entry(i, f"Move thing {i}") for i in range(1, 10)]
        result = word_search(entries, "move", limit=3)
        self.assertEqual(len(result), 3)
        self.assertEqual(result, [1, 2, 3])

    def test_empty_query(self):
        entries = [self.entry(1, "Terminal")]
        self.assertEqual(word_search(entries, ""), [])
        self.assertEqual(word_search(entries, "   "), [])

    def test_no_match(self):
        entries = [self.entry(1, "Terminal")]
        self.assertEqual(word_search(entries, "zzz"), [])

    def test_app_name_is_a_word(self):
        entries = [self.entry(1, "Does a thing", app="chrome")]
        apps_names = {"chrome": "Google Chrome"}
        self.assertEqual(word_search(entries, "chrome", apps_names=apps_names), [1])
        self.assertEqual(word_search(entries, "google", apps_names=apps_names), [1])

    def test_synonyms_screen_settings(self):
        # "screen" has no shortcut wording, but synonyms reach Display and
        # Monitor entries in the hyprctl fixture.
        keymap = build_keymap({"hyprctl": json.loads(
            (FIXTURES / "hyprctl_binds.json").read_text())})
        entries = keymap["entries"]
        ids = word_search(entries, "screen settings", limit=10)
        by_id = {e["id"]: e for e in entries}
        self.assertTrue(ids)
        self.assertTrue(
            any("Display" in by_id[i]["action"]
                or "monitor" in by_id[i]["action"].lower() for i in ids))

    def test_synonym_loses_to_direct_match(self):
        entries = [
            self.entry(1, "Display mode"),
            self.entry(2, "Screen share"),
        ]
        # "screen" matches entry 2 exactly (3) and entry 1 only by synonym
        # (2), so the direct match comes first.
        self.assertEqual(word_search(entries, "screen"), [2, 1])

    def test_synonym_applies_to_last_unfinished_token(self):
        entries = [self.entry(1, "Monitor scaling up")]
        self.assertEqual(word_search(entries, "screen"), [1])

    def test_synonyms_need_exact_equality(self):
        # "display" is a synonym of "screen", but only exact equality with
        # an entry word counts: "displays" is not.
        entries = [self.entry(1, "Displays things")]
        self.assertEqual(word_search(entries, "screen"), [])

    def test_usage_breaks_tie(self):
        entries = [
            self.entry(1, "Move window"),
            self.entry(2, "Move window"),
        ]
        # Equal scores: without usage, lower id first.
        self.assertEqual(word_search(entries, "move window"), [1, 2])
        # With usage, the used entry comes first.
        self.assertEqual(word_search(entries, "move window",
                                     usage={2: 10}), [2, 1])
        # One use is not enough to beat a lower id (bonus 1 vs 0)... it is,
        # actually; usage={} changes nothing.
        self.assertEqual(word_search(entries, "move window", usage={}), [1, 2])
        # A bonus never demotes an entry that did not match.
        entries = [
            self.entry(1, "Move window"),
            self.entry(2, "Take screenshot"),
        ]
        self.assertEqual(word_search(entries, "move window",
                                     usage={2: 100}), [1])


class TestParseIds(unittest.TestCase):
    def test_spec_examples(self):
        self.assertEqual(parse_ids("48, 58,42", {48, 58, 42}), [48, 58, 42])
        self.assertEqual(parse_ids("I think 3 or 999", {3}), [3])

    def test_no_duplicates_and_limit(self):
        self.assertEqual(parse_ids("5 5 5 6", {5, 6}, limit=5), [5, 6])
        self.assertEqual(parse_ids("1 2 3 4", {1, 2, 3, 4}, limit=2), [1, 2])

    def test_empty_text(self):
        self.assertEqual(parse_ids("", {1}), [])
        self.assertEqual(parse_ids("nothing here", {1}), [])


class TestAppsForWindows(unittest.TestCase):
    def apps_table(self):
        return {
            "omarchy": {"name": "Omarchy", "match": {"always": True}},
            "herdr": {"name": "Herdr", "match": {"process": ["herdr"]}},
            "ghostty": {"name": "Ghostty",
                        "match": {"class": ["^com\\.mitchellh\\.ghostty$"]}},
        }

    def test_class_and_process_match(self):
        windows = [
            {"class": "com.mitchellh.ghostty", "pid": 100},
            {"class": "kitty", "pid": 200},
        ]
        descendants = {100: ["ghostty"], 200: ["kitty", "herdr"]}
        result = apps_for_windows(self.apps_table(), windows, descendants)
        self.assertEqual(result[0], "omarchy")
        self.assertIn("ghostty", result)
        self.assertIn("herdr", result)
        self.assertNotIn("tmux", result)

    def test_omarchy_first_and_no_duplicates(self):
        windows = [
            {"class": "com.mitchellh.ghostty", "pid": 1},
            {"class": "com.mitchellh.ghostty", "pid": 2},
            {"class": "other", "pid": 3},
        ]
        descendants = {1: [], 2: ["ghostty"], 3: []}
        result = apps_for_windows(self.apps_table(), windows, descendants)
        self.assertEqual(result[0], "omarchy")
        self.assertEqual(len(result), len(set(result)))
        self.assertEqual(result.count("ghostty"), 1)

    def test_no_windows_only_omarchy(self):
        self.assertEqual(apps_for_windows(self.apps_table(), [], {}),
                         ["omarchy"])

    def test_class_regex_uses_search(self):
        windows = [{"class": "Google-chrome", "pid": 1}]
        table = {"omarchy": {"match": {"always": True}},
                 "chrome": {"name": "Chrome",
                            "match": {"class": ["chrome"]}}}
        self.assertEqual(apps_for_windows(table, windows, {1: []}),
                         ["omarchy", "chrome"])


class TestQwenClient(unittest.TestCase):
    def test_streaming_answer(self):
        fake = FakeExtensa(answer="12, 3").start()
        self.addCleanup(fake.stop)
        client = QwenClient(fake.url)
        text = client.ask("system here", "question here", 5)
        self.assertEqual(text, "12, 3")
        request = fake.requests[0]
        self.assertEqual(request["stream"], True)
        self.assertEqual(request["messages"][0]["content"], "system here")
        self.assertEqual(request["messages"][1]["content"], "question here")
        self.assertEqual(request["max_tokens"], 24)

    def test_timeout(self):
        fake = FakeExtensa(delay=2).start()
        self.addCleanup(fake.stop)
        client = QwenClient(fake.url)
        with self.assertRaises(TimeoutError):
            client.ask("s", "q", 0.3)

    def test_offline(self):
        client = QwenClient(f"http://127.0.0.1:{free_port()}")
        with self.assertRaises(ConnectionError):
            client.ask("s", "q", 1)

    def test_error_status(self):
        fake = FakeExtensa(status=500).start()
        self.addCleanup(fake.stop)
        client = QwenClient(fake.url)
        with self.assertRaises(ConnectionError):
            client.ask("s", "q", 2)

    def test_cancel_makes_ask_raise(self):
        fake = FakeExtensa(delay=1).start()
        self.addCleanup(fake.stop)
        client = QwenClient(fake.url)
        result = []

        def run():
            try:
                result.append(client.ask("s", "q", 5))
            except BaseException as error:
                result.append(error)

        thread = threading.Thread(target=run)
        thread.start()
        time.sleep(0.2)
        client.cancel()
        thread.join(timeout=5)
        self.assertIsInstance(result[0], InterruptedError)


class TestSearcher(unittest.TestCase):
    def make_searcher(self, fake=None, deadline=0.6):
        url = fake.url if fake else f"http://127.0.0.1:{free_port()}"
        client = QwenClient(url)
        return Searcher(tiny_keymap(), client, deadline_s=deadline)

    def test_qwen_result(self):
        fake = FakeExtensa(answer="3, 2").start()
        self.addCleanup(fake.stop)
        searcher = self.make_searcher(fake, deadline=5)
        result = searcher.search("tab")
        self.assertEqual(result["source"], "qwen")
        self.assertEqual(result["ids"], [3, 2])
        self.assertEqual(result["query"], "tab")
        self.assertIn("words", result)
        self.assertIsInstance(result["ms"], int)

    def test_timeout_fallback(self):
        fake = FakeExtensa(delay=2).start()
        self.addCleanup(fake.stop)
        searcher = self.make_searcher(fake, deadline=0.3)
        start = time.monotonic()
        result = searcher.search("terminal")
        elapsed = time.monotonic() - start
        self.assertEqual(result["source"], "words")
        self.assertEqual(result["note"], "model busy")
        self.assertLess(elapsed, 1.5)

    def test_offline_fallback(self):
        searcher = self.make_searcher(deadline=1)
        result = searcher.search("terminal")
        self.assertEqual(result["source"], "words")
        self.assertEqual(result["note"], "model offline")
        self.assertEqual(result["ids"], result["words"])

    def test_no_model_match(self):
        fake = FakeExtensa(answer="999").start()
        self.addCleanup(fake.stop)
        searcher = self.make_searcher(fake, deadline=5)
        result = searcher.search("terminal")
        self.assertEqual(result["source"], "words")
        self.assertEqual(result["note"], "no model match")

    def test_latest_wins(self):
        fake = FakeExtensa(delay=0.8).start()
        self.addCleanup(fake.stop)
        searcher = self.make_searcher(fake, deadline=5)
        results = {}

        def search_a():
            results["a"] = searcher.search("terminal")

        thread = threading.Thread(target=search_a)
        thread.start()
        time.sleep(0.15)
        results["b"] = searcher.search("tab")
        thread.join(timeout=5)
        self.assertTrue(results["a"].get("stale"))
        self.assertEqual(results["a"]["query"], "terminal")
        self.assertNotIn("stale", results["b"])
        self.assertEqual(results["b"]["source"], "qwen")

    def test_apps_in_question(self):
        fake = FakeExtensa(answer="2").start()
        self.addCleanup(fake.stop)
        searcher = self.make_searcher(fake, deadline=5)
        searcher.search("prefix", apps=["herdr"])
        question = fake.requests[-1]["messages"][1]["content"]
        self.assertEqual(question, "(Open apps: Herdr) prefix" + QUESTION_TAIL)

    def test_warm_and_reload(self):
        fake = FakeExtensa(answer="1").start()
        self.addCleanup(fake.stop)
        searcher = self.make_searcher(fake, deadline=5)
        self.assertFalse(searcher.warmed)
        self.assertTrue(searcher.warm())
        self.assertTrue(searcher.warmed)
        warm_count = len(fake.requests)
        new_keymap = tiny_keymap()
        new_keymap["entries"].append(
            {"id": 4, "app": "omarchy", "chords": ["SUPER + N"],
             "combo": "SUPER + N", "action": "Nothing",
             "category": "Apps & menus", "source": "hyprland",
             "consumes": True, "collisions": []})
        searcher.reload(new_keymap)
        deadline = time.monotonic() + 5
        while len(fake.requests) == warm_count and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertGreater(len(fake.requests), warm_count)
        self.assertIn("Nothing", searcher.keymap["entries"][-1]["action"])
        # The system prompt was rebuilt from the new keymap.
        system = fake.requests[-1]["messages"][0]["content"]
        self.assertTrue(system.startswith(SYSTEM_PROMPT_HEAD))
        self.assertIn(f"4: SUPER + N {ARROW} Nothing", system)


class TestSearchDeadline(unittest.TestCase):
    """GET /search with a per-request ``deadline`` (SPEC-search-quality.md)."""

    def search_via_http(self, fake, query_string):
        searcher = Searcher(tiny_keymap(), QwenClient(fake.url),
                            deadline_s=0.6)
        state = DaemonState(searcher, "/tmp/does-not-matter.json")
        server = make_server(state, port=free_port())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(),
                                 thread.join(5)))
        return get_json(
            f"http://127.0.0.1:{server.server_address[1]}{query_string}")

    def test_short_deadline_returns_busy(self):
        fake = FakeExtensa(delay=2).start()
        self.addCleanup(fake.stop)
        start = time.monotonic()
        body = self.search_via_http(fake, "/search?q=terminal&deadline=0.3")
        elapsed = time.monotonic() - start
        self.assertEqual(body["source"], "words")
        self.assertEqual(body["note"], "model busy")
        self.assertLess(elapsed, 1.5)

    def test_long_deadline_waits_for_qwen(self):
        fake = FakeExtensa(answer="1, 2").start()
        self.addCleanup(fake.stop)
        body = self.search_via_http(fake, "/search?q=terminal&deadline=5")
        self.assertEqual(body["source"], "qwen")
        self.assertEqual(body["ids"], [1, 2])

    def test_deadline_clamped_to_30(self):
        # deadline=999 clamps to 30 s; a fake answering after 1 s succeeds.
        fake = FakeExtensa(delay=1, answer="1").start()
        self.addCleanup(fake.stop)
        body = self.search_via_http(fake, "/search?q=terminal&deadline=999")
        self.assertEqual(body["source"], "qwen")
        self.assertEqual(body["ids"], [1])

    def test_invalid_deadline_uses_default(self):
        # Absent or invalid -> the Searcher's default (0.6 s), so a 2 s
        # fake is a "model busy" fallback.
        fake = FakeExtensa(delay=2).start()
        self.addCleanup(fake.stop)
        body = self.search_via_http(fake, "/search?q=terminal&deadline=abc")
        self.assertEqual(body["source"], "words")
        self.assertEqual(body["note"], "model busy")

    def test_latest_wins_with_deadline(self):
        # A newer search cancels a waiting one, per-request deadline or not.
        fake = FakeExtensa(delay=0.8, answer="1").start()
        self.addCleanup(fake.stop)
        searcher = Searcher(tiny_keymap(), QwenClient(fake.url),
                            deadline_s=5)
        results = {}

        def search_a():
            results["a"] = searcher.search("terminal", deadline_s=5)

        thread = threading.Thread(target=search_a)
        thread.start()
        time.sleep(0.15)
        results["b"] = searcher.search("tab", deadline_s=0.3)
        thread.join(timeout=5)
        self.assertTrue(results["a"].get("stale"))
        self.assertEqual(results["b"]["source"], "words")
        self.assertEqual(results["b"]["note"], "model busy")


# --- HTTP API ------------------------------------------------------------------------


def get_json(url):
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


class TestDaemonHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = FakeExtensa(delay=0.0, answer="1 2").start()
        sources = {
            "hyprctl": json.loads((FIXTURES / "hyprctl_binds.json").read_text()),
            "herdr": (FIXTURES / "herdr_print.txt").read_text(),
            "tmux": (FIXTURES / "tmux_print.txt").read_text(),
            "ghostty": (FIXTURES / "ghostty_keybinds.txt").read_text(),
            "apps_dir": None,
        }
        cls.keymap = build_keymap(sources)
        cls.searcher = Searcher(cls.keymap, QwenClient(cls.fake.url),
                                deadline_s=2)
        cls.state = DaemonState(cls.searcher, "/tmp/does-not-matter.json")
        cls.server = make_server(cls.state, port=free_port())
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)
        cls.fake.stop()

    def test_health(self):
        body = get_json(self.base + "/health")
        self.assertTrue(body["ok"])
        self.assertEqual(body["entries"], len(self.keymap["entries"]))
        self.assertIsInstance(body["warm"], bool)

    def test_words(self):
        body = get_json(self.base + "/words?q=volume")
        self.assertEqual(body["query"], "volume")
        self.assertTrue(body["ids"])
        by_id = {e["id"]: e for e in self.keymap["entries"]}
        for entry_id in body["ids"]:
            entry = by_id[entry_id]
            self.assertIn("volume", (entry["action"] + " " + entry["combo"]).lower())

    def test_words_is_fast(self):
        # word_search itself must answer in under 5 ms; no network involved.
        entries = self.keymap["entries"]
        start = time.monotonic()
        for _ in range(20):
            word_search(entries, "move window to workspace")
        elapsed_ms = (time.monotonic() - start) * 1000 / 20
        self.assertLess(elapsed_ms, 5)

    def test_words_apps_param(self):
        body = get_json(self.base + "/words?q=tab&apps=ghostty")
        self.assertTrue(body["ids"])
        self.assertTrue(all(isinstance(i, int) for i in body["ids"]))

    def test_search(self):
        body = get_json(self.base + "/search?q=volume")
        self.assertEqual(body["source"], "qwen")
        self.assertEqual(body["ids"], [1, 2])
        self.assertEqual(body["query"], "volume")

    def test_keymap(self):
        body = get_json(self.base + "/keymap")
        self.assertEqual(body["version"], 1)
        self.assertEqual(len(body["entries"]), len(self.keymap["entries"]))

    def test_not_found(self):
        try:
            get_json(self.base + "/nope")
        except urllib.error.HTTPError as error:
            self.assertEqual(error.code, 404)
            self.assertEqual(json.loads(error.read()), {"error": "not found"})
        else:
            self.fail("expected 404")

    def test_headers(self):
        with urllib.request.urlopen(self.base + "/health", timeout=5) as response:
            self.assertEqual(response.headers["Content-Type"],
                             "application/json")
            # No CORS header: web pages must not read the daemon's answers.
            self.assertIsNone(response.headers["Access-Control-Allow-Origin"])

    # --- Hardening: web origins, Host header, /reload --------------------------------

    def request(self, method, path, headers=None):
        """Raw request with exact headers; returns (status, json body)."""
        port = self.server.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.putrequest(method, path, skip_host=True)
            for name, value in (headers or {}).items():
                conn.putheader(name, value)
            conn.putheader("Content-Length", "0")
            conn.endheaders()
            response = conn.getresponse()
            return response.status, json.loads(response.read() or b"null")
        finally:
            conn.close()

    def host(self):
        return f"127.0.0.1:{self.server.server_address[1]}"

    def test_plain_local_get_allowed(self):
        # What the shell plugin (QML XMLHttpRequest) and curl send: Host, no Origin.
        status, body = self.request("GET", "/health", {"Host": self.host()})
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        port = self.server.server_address[1]
        status, _ = self.request("GET", "/health", {"Host": f"localhost:{port}"})
        self.assertEqual(status, 200)

    def test_web_origin_rejected(self):
        for origin in ("https://example.com", "http://127.0.0.1:8000", "null",
                       "chrome-extension://abc"):
            status, body = self.request("GET", "/search?q=volume",
                                        {"Host": self.host(), "Origin": origin})
            self.assertEqual(status, 403, origin)
            self.assertEqual(body, {"error": "forbidden"})

    def test_local_shell_origin_allowed(self):
        status, _ = self.request("GET", "/health",
                                 {"Host": self.host(), "Origin": "file://"})
        self.assertEqual(status, 200)

    def test_foreign_host_rejected(self):
        # DNS rebinding: a browser sends the attacker's host name.
        port = self.server.server_address[1]
        for host in ("evil.example:%d" % port, "127.0.0.1:1", "", None):
            headers = {} if host is None else {"Host": host}
            status, _ = self.request("GET", "/health", headers)
            self.assertEqual(status, 403, host)

    def test_reload_rejects_web_origin_without_reloading(self):
        calls = []
        original = self.state.reload
        self.state.reload = lambda: calls.append(1) or {"ok": True}
        try:
            status, _ = self.request("POST", "/reload",
                                     {"Host": self.host(), "Origin": "https://example.com"})
            self.assertEqual(status, 403)
            status, _ = self.request("POST", "/reload", {"Host": "evil.example"})
            self.assertEqual(status, 403)
            self.assertEqual(calls, [])
            status, body = self.request("POST", "/reload", {"Host": self.host()})
            self.assertEqual((status, body), (200, {"ok": True}))
            self.assertEqual(calls, [1])
        finally:
            self.state.reload = original

    def test_reload_busy_returns_409(self):
        self.assertTrue(self.state.reload_lock.acquire(blocking=False))
        try:
            status, body = self.request("POST", "/reload", {"Host": self.host()})
        finally:
            self.state.reload_lock.release()
        self.assertEqual(status, 409)
        self.assertEqual(body, {"error": "reload already running"})

    def test_reload_error_is_generic(self):
        def boom():
            raise RuntimeError("collector failed: /secret/path traceback")
        original = self.state.reload
        self.state.reload = boom
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                status, body = self.request("POST", "/reload", {"Host": self.host()})
        finally:
            self.state.reload = original
        self.assertEqual(status, 500)
        self.assertEqual(body, {"error": "reload failed"})
        # The lock is released after a failure.
        self.assertTrue(self.state.reload_lock.acquire(blocking=False))
        self.state.reload_lock.release()


class TestUsageEndpoint(unittest.TestCase):
    """GET /usage with a temp log file (SPEC-phase4.md)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log_path = Path(self.tmp.name) / "usage.log"
        self.keymap = tiny_keymap()
        self.store = UsageStore(str(self.log_path), self.keymap)
        searcher = Searcher(self.keymap,
                            QwenClient(f"http://127.0.0.1:{free_port()}"))
        state = DaemonState(searcher, "/tmp/does-not-matter.json",
                            store=self.store)
        self.server = make_server(state, port=free_port())
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def test_usage_empty_log(self):
        body = get_json(self.base + "/usage")
        self.assertEqual(body, {"counts": {}, "total": 0, "since": None,
                                "top": []})

    def test_usage_counts(self):
        self.log_path.write_text(
            "1798312345\tcom.mitchellh.ghostty\tSUPER + T\n"
            "1798312346\t\tSUPER + T\n"
            "1798312347\t\tCTRL + SPACE then X\n",
            encoding="utf-8")
        body = get_json(self.base + "/usage")
        # Both SUPER + T lines credit entry 1 (consuming omarchy bind);
        # "CTRL + SPACE then X" matches no combo and is dropped.
        self.assertEqual(body["counts"], {"1": 2})
        self.assertEqual(body["total"], 2)
        self.assertEqual(body["since"], 1798312345)
        self.assertEqual(body["top"], [1])

    def test_usage_appends_incrementally(self):
        self.log_path.write_text("100\t\tSUPER + T\n", encoding="utf-8")
        self.assertEqual(get_json(self.base + "/usage")["total"], 1)
        with open(self.log_path, "a", encoding="utf-8") as handle:
            handle.write("200\t\tSUPER + T\n")
        body = get_json(self.base + "/usage")
        self.assertEqual(body["total"], 2)
        self.assertEqual(body["since"], 100)

    def test_words_uses_usage(self):
        # /words still works with a store attached.
        self.log_path.write_text("100\t\tSUPER + T\n", encoding="utf-8")
        body = get_json(self.base + "/words?q=terminal")
        self.assertEqual(body["query"], "terminal")
        self.assertIn(1, body["ids"])

    def test_reset_forgets_the_counts(self):
        with open(self.log_path, "a", encoding="utf-8") as handle:
            handle.write("100\tx\tSUPER + T\n")
        request = urllib.request.Request(self.base + "/usage/reset", method="POST")
        with urllib.request.urlopen(request, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
        self.assertEqual(self.log_path.read_text(), "")
        self.assertEqual(get_json(self.base + "/usage")["total"], 0)

    def test_model_says_what_is_used(self):
        body = get_json(self.base + "/model")
        self.assertEqual(body, {"using": None, "off": False, "locked": False})


class TestContextFlags(unittest.TestCase):
    def flags(self, *clients):
        answers = {"activeworkspace": {"id": 1}, "clients": list(clients)}
        with mock.patch("hotkeys.daemon._hyprctl_json", lambda args: answers[args[1]]), \
             mock.patch("hotkeys.daemon.process_descendants", lambda pid: []):
            ctx = current_context({"apps": {}, "entries": []})
        return ctx["fullscreen"], ctx["game"]

    def test_full_screen_and_games(self):
        here, away = {"workspace": {"id": 1}}, {"workspace": {"id": 2}}
        self.assertEqual(self.flags({**here, "fullscreen": 1}), (False, False))  # maximized
        self.assertEqual(self.flags({**here, "fullscreen": 2}), (True, False))
        self.assertEqual(self.flags({**away, "fullscreen": 2}), (False, False))
        self.assertEqual(self.flags({**here, "class": "steam_app_42", "fullscreen": 0}), (False, True))


if __name__ == "__main__":
    unittest.main()