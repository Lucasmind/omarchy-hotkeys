"""Finding a model server, and talking to the kinds it can find."""

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

from hotkeys import models
from hotkeys.daemon import QwenClient
from hotkeys.models import AutoClient, Server, find_server

GB = 1_000_000_000
NOWHERE = "http://127.0.0.1:9"


class FakeServer:
    """Serves canned GET answers; POST answers come from ``on_post(path, body)``."""

    def __init__(self, gets=None, on_post=None):
        self.posts, self.auth = [], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def reply(self, status, text):
                self.send_response(status)
                self.end_headers()
                try:
                    for part in [text] if isinstance(text, str) else text:
                        self.wfile.write(part.encode())
                except OSError:
                    pass

            def do_GET(self):
                outer.auth.append(self.headers.get("Authorization"))
                found = (gets if gets is not None else {}).get(self.path)
                self.reply(200 if found is not None else 404, json.dumps(found))

            def do_POST(self):
                outer.auth.append(self.headers.get("Authorization"))
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.posts.append((self.path, body))
                self.reply(*on_post(self.path, body))

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, args=(0.05,), daemon=True).start()

    def stop(self):
        self.http.shutdown()
        self.http.server_close()


def ollama_gets(tags, ps=()):
    return {"/api/tags": {"models": list(tags)}, "/api/ps": {"models": list(ps)}}


class Base(unittest.TestCase):
    def serve(self, gets=None, on_post=None):
        fake = FakeServer(gets, on_post)
        self.addCleanup(fake.stop)
        return fake

    def only(self, ollama=NOWHERE, lm=NOWHERE, others=(), omarchy=None):
        """Point the usual places at the fakes, so a real server is never found."""
        for name, value in (("OLLAMA_URL", ollama), ("LM_STUDIO_URL", lm),
                            ("OPENAI_URLS", tuple(others)),
                            ("_omarchy", lambda model: omarchy)):
            patch = mock.patch.object(models, name, value)
            patch.start()
            self.addCleanup(patch.stop)


class TestFindServer(Base):
    def test_nothing_running(self):
        self.only()
        self.assertIsNone(find_server())

    def test_ollama_prefers_a_loaded_model(self):
        fake = self.serve(ollama_gets(
            [{"name": "small:latest", "size": 6 * GB}, {"name": "big:latest", "size": 20 * GB}],
            [{"name": "big:latest", "context_length": 32768}]))
        self.only(ollama=fake.url)
        found = find_server()
        self.assertEqual((found.model, found.api, found.context),
                         ("big:latest", "ollama", 32768))

    def test_ollama_picks_the_smallest_good_enough(self):
        fake = self.serve(ollama_gets([
            {"name": "small:latest", "size": 3 * GB}, {"name": "mid:latest", "size": 7 * GB},
            {"name": "big:latest", "size": 20 * GB}, {"name": "nomic-embed-text:latest", "size": 6 * GB},
            {"name": "other:latest", "size": 6 * GB, "capabilities": ["embedding"]}]))
        self.only(ollama=fake.url)
        self.assertEqual(find_server().model, "mid:latest")

    def test_small_ollama_models_only_when_named(self):
        fake = self.serve(ollama_gets([{"name": "small:latest", "size": 3 * GB}],
                                      [{"name": "small:latest", "context_length": 4096}]))
        self.only(ollama=fake.url)
        self.assertIsNone(find_server())
        self.assertEqual(find_server(model="small").model, "small:latest")

    def test_ollama_cloud_models_are_never_picked(self):
        fake = self.serve(ollama_gets([
            {"name": "gpt-oss:120b-cloud", "size": 9 * GB},
            {"name": "renamed:latest", "size": 9 * GB, "remote_host": "https://ollama.com:443"}]))
        self.only(ollama=fake.url)
        self.assertIsNone(find_server())
        self.assertIsNone(find_server(model="renamed"))
        # Naming both the address and the model is a choice.
        self.assertEqual(find_server(fake.url, "renamed").model, "renamed:latest")

    def test_ollama_without_models_falls_through(self):
        empty = self.serve(ollama_gets([]))
        other = self.serve({"/v1/models": {"data": [{"id": "m"}]}})
        self.only(ollama=empty.url, others=[other.url])
        self.assertEqual(find_server().url, other.url)

    def test_lm_studio_prefers_a_loaded_model(self):
        fake = self.serve({"/api/v0/models": {"data": [
            {"id": "embed", "type": "embeddings", "state": "loaded"},
            {"id": "a", "type": "llm", "state": "not-loaded"},
            {"id": "b", "type": "vlm", "state": "loaded"}]}})
        self.only(lm=fake.url)
        self.assertEqual(find_server().model, "b")

    def test_a_web_server_on_the_port_is_ignored(self):
        fake = self.serve({"/v1/models": ["not", "a", "model", "list"]})
        self.only(others=[fake.url])
        self.assertIsNone(find_server())

    def test_named_address(self):
        fake = self.serve({"/v1/models": {"data": [{"id": "first"}]}})
        self.only()
        self.assertEqual(find_server(fake.url + "/v1").model, "first")
        self.assertEqual(find_server(fake.url, "mine", "secret").model, "mine")
        self.assertEqual(fake.auth[-1], "Bearer secret")


class TestOmarchy(unittest.TestCase):
    ROW = {"unit": "active", "kind": "text", "endpoint": "http://127.0.0.1:11435/v1"}

    def find(self, rows, last=None, model=None, key="k" * 20):
        out = json.dumps({"models": rows, "last": last})
        with TemporaryDirectory() as folder:
            path = Path(folder) / "key"
            path.write_text(key + "\n")
            with mock.patch.object(models, "OMARCHY_KEY", path):
                return models._omarchy(model, run=lambda *a, **k: SimpleNamespace(stdout=out))

    def test_running_text_model(self):
        found = self.find({"qwen": self.ROW})
        self.assertEqual((found.url, found.model, found.key),
                         ("http://127.0.0.1:11435", "qwen", "k" * 20))

    def test_skips_stopped_image_and_remote_models(self):
        self.assertIsNone(self.find({
            "stopped": {**self.ROW, "unit": "inactive"}, "pictures": {**self.ROW, "kind": "image"},
            "elsewhere": {**self.ROW, "endpoint": "https://box.example.ts.net/v1"}}))

    def test_last_started_wins(self):
        self.assertEqual(self.find({"a": self.ROW, "b": self.ROW}, last="b").model, "b")

    def test_command_missing(self):
        def missing(*args, **kwargs):
            raise FileNotFoundError
        self.assertIsNone(models._omarchy(None, run=missing))


def sse(text):
    return f'data: {json.dumps({"choices": [{"delta": {"content": text}}]})}\n\ndata: [DONE]\n\n'


class TestRequests(Base):
    def test_reasoning_effort_falls_back(self):
        def post(path, body):
            if body.get("reasoning_effort") == "off":
                return 400, '{"error": "invalid reasoning value"}'
            return 200, sse("7")
        fake = self.serve(on_post=post)
        client = QwenClient(fake.url, "m")
        self.assertEqual(client.ask("s", "q", 5), "7")
        self.assertEqual(client.ask("s", "q", 5), "7")
        self.assertEqual([b.get("reasoning_effort") for _, b in fake.posts],
                         ["off", "none", "none"])

    def test_rejected_either_way_is_offline_with_the_reason(self):
        fake = self.serve(on_post=lambda p, b: (400, "no such thing"))
        with self.assertRaisesRegex(ConnectionError, "no such thing"):
            QwenClient(fake.url).ask("s", "q", 5)
        self.assertNotIn("reasoning_effort", fake.posts[-1][1])

    def test_ollama_native_request(self):
        lines = "\n".join(json.dumps({"message": {"content": c}, "done": False}) for c in ("4", "8"))
        fake = self.serve(on_post=lambda p, b: (200, lines + "\n"))
        client = QwenClient(fake.url, "m", api="ollama", context=4096)
        self.assertEqual(client.ask("x" * 24000, "q", 5), "48")
        path, body = fake.posts[0]
        self.assertEqual(path, "/api/chat")
        self.assertIs(body["think"], False)
        self.assertGreaterEqual(body["options"]["num_ctx"], 24000 // 3)

    def test_ollama_keeps_a_larger_loaded_context(self):
        fake = self.serve(on_post=lambda p, b: (200, "{}\n"))
        QwenClient(fake.url, "m", api="ollama", context=65536).ask("s", "q", 5)
        self.assertEqual(fake.posts[0][1]["options"]["num_ctx"], 65536)

    def test_pauses_between_words_do_not_cut_the_answer(self):
        def words():
            for word in ("48", ", ", "58"):
                time.sleep(0.1)
                yield f'data: {json.dumps({"choices": [{"delta": {"content": word}}]})}\n\n'
        fake = self.serve(on_post=lambda p, b: (200, words()))
        self.assertEqual(QwenClient(fake.url).ask("s", "q", 5), "48, 58")

    def test_deadline_holds_while_words_keep_coming(self):
        def words():
            for _ in range(40):
                time.sleep(0.05)
                yield ": still here\n"
        fake = self.serve(on_post=lambda p, b: (200, words()))
        start = time.monotonic()
        with self.assertRaises(TimeoutError):
            QwenClient(fake.url).ask("s", "q", 0.3)
        self.assertLess(time.monotonic() - start, 1)

    def test_key_is_sent(self):
        fake = self.serve(on_post=lambda p, b: (200, sse("1")))
        QwenClient(fake.url, "m", key="secret").ask("s", "q", 5)
        self.assertEqual(fake.auth, ["Bearer secret"])

    def test_warming_is_not_dropped_by_a_question(self):
        def slow(path, body):
            time.sleep(0.5)
            return 200, sse("1")
        client = QwenClient(self.serve(on_post=slow).url)
        out = []
        warm = threading.Thread(target=lambda: out.append(
            client.ask("s", "warm up", 5, cancellable=False)))
        warm.start()
        time.sleep(0.15)
        client.cancel()
        warm.join(5)
        self.assertEqual(out, ["1"])


class TestAutoClient(unittest.TestCase):
    SERVER = Server("fake", "http://x", "m")

    def test_offline_then_found_later(self):
        answers = [None, self.SERVER]
        client = AutoClient(lambda s: SimpleNamespace(ask=lambda *a, **k: "5", cancel=lambda: None),
                            find=lambda: answers.pop(0))
        with self.assertRaises(ConnectionError):
            client.ask("s", "q", 2)
        with self.assertRaises(ConnectionError):  # does not look again at once
            client.ask("s", "q", 2)
        self.assertEqual(len(answers), 1)
        client._looked_at -= client.RETRY_S
        self.assertEqual(client.ask("s", "q", 2), "5")
        self.assertEqual(client.server, self.SERVER)

    def test_slow_search_is_busy_not_offline(self):
        client = AutoClient(lambda s: None, find=lambda: time.sleep(0.5))
        with self.assertRaises(TimeoutError):
            client.ask("s", "q", 0.05)

    def test_looks_again_after_the_server_goes_away(self):
        looks = []

        def gone(*args, **kwargs):
            raise ConnectionError("gone")
        client = AutoClient(lambda s: SimpleNamespace(ask=gone, cancel=lambda: None),
                            find=lambda: looks.append(1) or self.SERVER)
        for _ in range(2):
            with self.assertRaises(ConnectionError):
                client.ask("s", "q", 2)
        self.assertEqual(len(looks), 2)


class ChoiceTest(Base):
    def test_list_models_marks_small_ones(self):
        ollama = self.serve(ollama_gets([{"name": "a:1", "size": 3 * GB}, {"name": "b:1", "size": 7 * GB},
                                         {"name": "c:cloud", "size": 9 * GB}]))
        other = self.serve({"/v1/models": {"data": [{"id": "x"}, {"id": "text-embed"}]}})
        self.only(ollama=ollama.url, others=[other.url])
        with mock.patch.object(models, "_omarchy_running", lambda: []):
            found = models.list_models()
        self.assertEqual([(m["model"], m.get("small")) for m in found],
                         [("a:1", True), ("b:1", False), ("x", None)])

    def test_omarchy_model_picked_by_address_gets_its_key(self):
        fake = self.serve({})  # refuses without the key
        running = Server("Omarchy local model", fake.url, "m", key="k")
        with mock.patch.object(models, "_omarchy_running", lambda: [running]):
            self.assertEqual(find_server(fake.url, "m"), running)
            self.assertIsNone(find_server(fake.url, "other"))

    def test_waits_for_a_server_that_is_still_starting(self):
        ready = time.monotonic() + 2.5  # longer than the first, quick look

        class Slow(dict):
            def get(self, path, default=None):
                time.sleep(max(0.0, ready - time.monotonic()))
                return super().get(path, default)
        fake = self.serve(Slow({"/v1/models": {"data": [{"id": "m"}]}}))
        self.only(others=[NOWHERE, fake.url])
        self.assertEqual(find_server().model, "m")
        ready = time.monotonic() + 2.5
        with mock.patch.object(models, "_omarchy_running", lambda: []):
            self.assertEqual([m["model"] for m in models.list_models()], ["m"])

    def test_a_new_choice_is_used_at_once(self):
        picked = ["a"]
        client = AutoClient(lambda s: SimpleNamespace(ask=lambda *a, **k: s.model, cancel=lambda: None),
                            find=lambda: None if picked[0] == "off" else Server("fake", "http://x", picked[0]),
                            choice=lambda: picked[0])
        self.assertEqual(client.ask("s", "q", 2), "a")
        picked[0] = "b"
        self.assertEqual(client.ask("s", "q", 2), "b")
        picked[0] = "off"
        with self.assertRaises(ConnectionError):
            client.ask("s", "q", 2)
        self.assertIsNone(client.server)

    def test_choice_from_the_settings_file(self):
        from hotkeys.daemon import chosen_model
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            self.assertIsNone(chosen_model(path))
            for text, want in (('{"model": "off"}', ("off",)), ('{"model": ""}', None), ("[]", None), ("{", None),
                               ('{"model": {"url": "http://x", "name": "m"}}', ("http://x", "m"))):
                path.write_text(text)
                self.assertEqual(chosen_model(path), want, text)


if __name__ == "__main__":
    unittest.main()
