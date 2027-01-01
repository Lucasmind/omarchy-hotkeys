"""Hotkey search daemon (SPEC-phase2.md).

A small local HTTP daemon for the Omarchy shell plugin. Word matches come
back instantly with no model; a local model ranks the keys using a fixed
prompt prefix its server can keep cached. ``hotkeys/models.py`` finds the
server, unless HOTKEYS_MODEL_URL or --model-url names one.

Run as ``python3 -m hotkeys.daemon [--port 18111] [--keymap PATH]
[--model-url URL] [--model NAME]``. Python standard library only.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from hotkeys.models import AutoClient, find_server, list_models
from hotkeys.usage import UsageStore, usage_bonus

__all__ = [
    "SYSTEM_PROMPT_HEAD",
    "numbered_lines",
    "word_search",
    "parse_ids",
    "QwenClient",
    "Searcher",
    "apps_for_windows",
    "process_descendants",
    "current_context",
    "DaemonState",
    "make_server",
    "main",
]

_ARROW = "→"  # →

SYSTEM_PROMPT_HEAD = (
    "You find keyboard shortcuts on this Linux desktop (Omarchy/Hyprland) "
    "and its apps. Below is the numbered list of every shortcut. The user's "
    "question may be unfinished because they are still typing: guess what "
    "they are asking for. Reply with ONLY the numbers of the best matching "
    "lines, best first, at most 5, comma-separated. No other text. Prefer a "
    "real shortcut; when no shortcut does it, give the matching [Omarchy "
    "menu] lines.\n\n"
)

# Repeated after the question: the list is long, and models lose the instruction.
QUESTION_TAIL = ("\n\nReply with ONLY the numbers of the best matching lines "
                 "from the list, best first, at most 5.")


# --- Keymap rendering ---------------------------------------------------------


def numbered_lines(keymap: dict) -> str:
    """One numbered line per entry, in id order, joined with newlines."""
    apps = keymap.get("apps", {})
    lines = []
    for entry in keymap.get("entries", []):
        app_id = entry.get("app", "")
        head = f"{entry['id']}: "
        if entry.get("source") == "menu":
            # A menu row: no combo, just the label path.
            lines.append(f"{head}[Omarchy menu] {entry['action']}")
            continue
        if app_id != "omarchy":
            name = (apps.get(app_id) or {}).get("name", app_id)
            head += f"[{name}] "
        line = f"{head}{entry['combo']} {_ARROW} {entry['action']}"
        collisions = entry.get("collisions") or []
        if collisions:
            line += f"  (clash: {collisions[0]['reason']})"
        lines.append(line)
    return "\n".join(lines)


# --- Word search ----------------------------------------------------------------

_WORD_RE = re.compile(r"[a-z0-9]+")


def _entry_words(entry: dict, apps_names: dict | None) -> list:
    app_id = entry.get("app", "")
    if apps_names:
        app_word = apps_names.get(app_id, app_id)
    else:
        app_word = app_id
    text = f"{entry.get('action', '')} {entry.get('combo', '')} {app_word}"
    return _WORD_RE.findall(text.lower())


STOP_WORDS = frozenset("""a an the to of in on for with and or is it my me i do does how what which where can
could would should key keys shortcut shortcuts hotkey hotkeys keybind keybinding press use using get make want
please this that there""".split())

# Words people type that mean the same as words in the keymap. When a query
# token is not itself a word of an entry, one of its synonyms being one
# still scores the token (at 2, below a direct match).
SYNONYMS: dict[str, list[str]] = {
    "screen": ["display", "monitor"],
    "display": ["monitor", "screen"],
    "monitor": ["display", "screen"],
    "settings": ["setup", "menu"],
    "setting": ["setup", "menu"],
    "preferences": ["setup", "menu"],
    "config": ["setup", "menu"],
    "wallpaper": ["background"],
    "background": ["wallpaper"],
    "picture": ["screenshot", "capture"],
    "photo": ["screenshot", "capture"],
    "image": ["screenshot", "capture"],
    "sound": ["volume", "audio"],
    "audio": ["volume", "sound"],
    "quiet": ["mute"],
    "silence": ["mute"],
    "quit": ["close"],
    "exit": ["close"],
    "kill": ["close", "force"],
    "browser": ["chrome"],
    "web": ["chrome"],
    "terminal": ["ghostty"],
    "shell": ["terminal", "ghostty"],
    "console": ["terminal", "ghostty"],
    "record": ["screenrecord"],
    "recording": ["screenrecord", "record"],
    "sleep": ["idle", "lock", "suspend"],
    "idle": ["lock", "suspend"],
    "away": ["idle", "lock", "suspend"],
    "screensaver": ["idle", "lock"],
    "wifi": ["network"],
    "internet": ["network", "wifi"],
    "network": ["wifi"],
    "keyboard": ["input", "language"],
    "language": ["input"],
    "layout": ["input", "language"],
    "colors": ["theme"],
    "colour": ["theme"],
    "dark": ["theme"],
    "light": ["theme"],
    "bigger": ["scaling", "zoom"],
    "larger": ["scaling", "zoom"],
    "zoom": ["scaling"],
    "scale": ["scaling", "zoom"],
    "power": ["system", "shutdown", "reboot"],
    "shutdown": ["system", "power", "reboot"],
    "restart": ["system", "power", "shutdown", "reboot"],
    "reboot": ["system", "power", "shutdown"],
    "clipboard": ["paste", "copy"],
    "emoji": ["emojis"],
    "notes": ["notification", "notifications"],
    "notification": ["notifications"],
}


def word_search(entries: list, query: str, limit: int = 5,
                apps: list | None = None,
                apps_names: dict | None = None,
                usage: dict | None = None) -> list:
    """Instant word matches: entry ids, best first, at most ``limit``.

    ``usage`` maps entry id -> uses; a matching entry gets a small bonus so
    shortcuts Rob actually uses rank first on ties.
    """
    raw = _WORD_RE.findall((query or "").lower())
    # Question filler ("how do i ...") matches everything and helps nothing. The unfinished last word is kept
    # unless the query ends with a space, so "how do i l" still uses "l".
    finished = raw if (query or "").endswith(" ") else raw[:-1]
    tokens = [t for t in finished if t not in STOP_WORDS] + ([] if (query or "").endswith(" ") or not raw else [raw[-1]])
    if tokens and tokens[-1] in STOP_WORDS and len(tokens[-1]) > 1 and tokens[-1] == (raw[-1] if raw else ""):
        tokens = tokens[:-1]
    if not tokens or limit <= 0:
        return []
    app_set = set(apps) if apps else set()
    last = len(tokens) - 1
    ranked = []
    for entry in entries:
        action = entry.get("action", "")
        action_low = action.lower()
        words = _entry_words(entry, apps_names)
        score = 0
        for index, token in enumerate(tokens):
            token_last = index == last
            if token in words or (token_last
                                  and any(w.startswith(token) for w in words)):
                token_score = 3
            elif any(w.startswith(token) for w in words):
                token_score = 2
            elif token in action_low:
                token_score = 1
            else:
                token_score = 0
            # A synonym of the token being a word of the entry scores 2, for
            # every token including the unfinished last one (exact equality).
            if token_score < 2:
                synonyms = SYNONYMS.get(token)
                if synonyms and any(s in words for s in synonyms):
                    token_score = 2
            score += token_score
        if score > 0:
            if app_set and entry.get("app") in app_set:
                score += 1
            if usage:
                score += usage_bonus(usage.get(entry["id"], 0))
            ranked.append((-score, len(action), entry["id"]))
    ranked.sort()
    return [entry_id for _neg, _len, entry_id in ranked[:limit]]


# --- Model answer parsing --------------------------------------------------------

_INT_RE = re.compile(r"\d+")


def parse_ids(text: str, valid: set, limit: int = 5) -> list:
    """The valid ids that appear in ``text``, in order, no duplicates."""
    ids = []
    for match in _INT_RE.findall(text or ""):
        number = int(match)
        if number in valid and number not in ids:
            ids.append(number)
            if len(ids) >= limit:
                break
    return ids


# --- Model client -----------------------------------------------------------------


class _Rejected(Exception):
    """The server understood the request and refused it (HTTP 400 or 422)."""


class QwenClient:
    """One streaming chat-completion request per ``ask``.

    ``cancel()`` may be called from another thread: it drops the in-flight
    request so ``ask`` raises ``InterruptedError``.
    """

    # Ways to ask for no thinking, tried in turn when a server rejects one.
    EFFORTS = ("off", "none", None)

    def __init__(self, base_url: str = "http://127.0.0.1:18101",
                 model: str = "local", api: str = "openai",
                 key: str | None = None, context: int = 0):
        parsed = urllib.parse.urlparse(base_url)
        self._host = parsed.hostname or "127.0.0.1"
        self._port = parsed.port or (443 if parsed.scheme == "https" else 80)
        self._https = parsed.scheme == "https"
        self._model = model
        self._api = api
        self._key = key
        self._context = context
        self._effort = 0
        self._lock = threading.Lock()
        self._sock = None
        self._generation = 0

    def cancel(self) -> None:
        """Close the in-flight connection, if any."""
        with self._lock:
            self._generation += 1
            sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)  # wakes the thread reading it
            except OSError:
                pass

    def _request(self, system: str, question: str) -> tuple:
        """(path, body) for one question."""
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": question}]
        if self._api == "ollama":
            # Ollama's default context can be 4096 tokens, which cuts the keymap
            # off, and only its own API can raise it. A model that is already
            # loaded with enough keeps its size, so it is not loaded again.
            need = (len(system) // 3 // 4096 + 2) * 4096
            return "/api/chat", {
                "model": self._model, "stream": True, "think": False,
                "options": {"num_ctx": max(need, self._context),
                            "num_predict": 24, "temperature": 0},
                "messages": messages}
        body = {"model": self._model, "stream": True, "max_tokens": 24,
                "temperature": 0, "messages": messages}
        effort = self.EFFORTS[self._effort]
        if effort:
            body["reasoning_effort"] = effort
        return "/v1/chat/completions", body

    def ask(self, system: str, question: str, deadline_s: float,
            cancellable: bool = True) -> str:
        """The model's answer. ``cancellable=False`` is for warming up: a new
        question does not drop it."""
        deadline = time.monotonic() + deadline_s
        while True:
            try:
                return self._ask_once(system, question,
                                      deadline - time.monotonic(), cancellable)
            except _Rejected as error:
                if self._api != "openai" or self._effort + 1 >= len(self.EFFORTS):
                    raise ConnectionError(str(error)) from None
                self._effort += 1

    def _ask_once(self, system: str, question: str, deadline_s: float,
                  cancellable: bool) -> str:
        path, request = self._request(system, question)
        body = json.dumps(request).encode("utf-8")
        headers = {"Content-Type": "application/json",
                   "Accept": "text/event-stream"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        deadline = time.monotonic() + deadline_s
        kind = http.client.HTTPSConnection if self._https else http.client.HTTPConnection
        conn = kind(self._host, self._port, timeout=max(0.05, deadline_s))
        with self._lock:
            generation = self._generation

        def check():
            if cancellable and self._generation != generation:
                raise InterruptedError("request cancelled")
            if time.monotonic() >= deadline:
                raise TimeoutError("the model did not answer in time")

        parts = []
        sock = None
        try:
            check()
            try:
                conn.request(
                    "POST", path, body=body, headers=headers)
                sock = conn.sock  # conn drops it when the server will close
                if cancellable:
                    with self._lock:
                        self._sock = sock
                    check()
                resp = conn.getresponse()
            except (InterruptedError, TimeoutError):
                raise
            except Exception as error:
                check()  # cancelled or deadline first, if either
                raise ConnectionError(f"server unreachable: {error}") from error
            if resp.status >= 400:
                detail = resp.read(300).decode("utf-8", "replace").strip()
                kind = _Rejected if resp.status in (400, 422) else ConnectionError
                raise kind(f"server answered HTTP {resp.status}: {detail}")
            check()
            while True:
                check()
                try:
                    # Wait up to the deadline: after one timeout a socket file
                    # can not be read again. cancel() ends the wait early.
                    sock.settimeout(max(0.01, deadline - time.monotonic()))
                    line = resp.readline()
                except Exception:
                    check()  # cancelled or deadline first, if either
                    break  # stream ended by the server
                if not line:
                    break  # end of stream
                text = line.decode("utf-8", "replace").strip()
                if self._api == "ollama":
                    payload = text  # one JSON object per line
                elif text.startswith("data:"):
                    payload = text[len("data:"):].strip()
                else:
                    continue
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                if not isinstance(chunk, dict):
                    continue
                if self._api == "ollama":
                    delta = chunk.get("message") or {}
                else:
                    delta = (chunk.get("choices") or [{}])[0].get("delta") or {}
                content = delta.get("content")
                if content:
                    parts.append(content)
            check()
            return "".join(parts)
        finally:
            with self._lock:
                if sock is not None and self._sock is sock:
                    self._sock = None
            try:
                conn.close()
            except Exception:
                pass


# --- Searcher ------------------------------------------------------------------------


class Searcher:
    """Thread-safe search: word matches at once, Qwen ranking if it makes it."""

    def __init__(self, keymap: dict, client: QwenClient,
                 deadline_s: float = 0.6, usage_store: UsageStore | None = None):
        self._lock = threading.Lock()
        self._client = client
        self._deadline_s = deadline_s
        self._sequence = 0
        self.warmed = False
        self._usage_store = usage_store
        self._install(keymap)

    def _install(self, keymap: dict) -> None:
        self._keymap = keymap
        self._system = SYSTEM_PROMPT_HEAD + numbered_lines(keymap)
        self._entries = keymap.get("entries", [])
        self._valid_ids = {entry["id"] for entry in self._entries}
        self._apps_names = {app_id: (meta or {}).get("name", app_id)
                            for app_id, meta in keymap.get("apps", {}).items()}

    @property
    def keymap(self) -> dict:
        return self._keymap

    @property
    def entries(self) -> list:
        return self._entries

    @property
    def apps_names(self) -> dict:
        return self._apps_names

    def model_info(self) -> dict | None:
        """The server found, for /health; None when there is none yet."""
        server = getattr(self._client, "server", None)
        return ({"server": server.name, "url": server.url, "model": server.model}
                if server else None)

    @property
    def entry_count(self) -> int:
        return len(self._entries)

    def search(self, query: str, apps: list | None = None,
               deadline_s: float | None = None) -> dict:
        """One search. ``deadline_s`` (seconds) overrides the searcher's
        default wait for the model; None uses it. A newer search still
        cancels a waiting one."""
        start = time.monotonic()
        with self._lock:
            self._sequence += 1
            sequence = self._sequence
            system = self._system
            entries = self._entries
            apps_names = self._apps_names
            wait_s = self._deadline_s if deadline_s is None else deadline_s
            if sequence > 1:
                self._client.cancel()

        usage = None
        if self._usage_store is not None:
            self._usage_store.refresh()
            usage = self._usage_store.counts()
        words = word_search(entries, query, apps=apps, apps_names=apps_names,
                            usage=usage)

        def ms():
            return int((time.monotonic() - start) * 1000)

        question = query
        if apps:
            names = [apps_names.get(app_id, app_id) for app_id in apps]
            question = f"(Open apps: {', '.join(names)}) {query}"

        def words_fallback(note):
            return {"query": query, "ids": words, "source": "words",
                    "note": note, "words": words, "ms": ms()}

        try:
            text = self._client.ask(system, question + QUESTION_TAIL, wait_s)
        except InterruptedError:
            return {"query": query, "stale": True, "ms": ms()}
        except TimeoutError:
            return words_fallback("model busy")
        except ConnectionError:
            return words_fallback("model offline")

        with self._lock:
            superseded = self._sequence > sequence
        if superseded:
            return {"query": query, "stale": True, "ms": ms()}

        ids = parse_ids(text, self._valid_ids)
        if ids:
            self.last_ok = time.monotonic()
            return {"query": query, "ids": ids, "source": "qwen",
                    "words": words, "ms": ms()}
        return words_fallback("no model match")

    def warm(self) -> bool:
        """Push the system prompt into the server's cache. True on success."""
        with self._lock:
            system = self._system
        try:
            self._client.ask(system, "warm up", 120, cancellable=False)
        except Exception:
            return False
        self.warmed = True
        self.last_ok = time.monotonic()
        return True

    def warm_until_ready(self, every_s: float = 10.0) -> None:
        """Keep trying warm() until the server answers (it may still be loading at login)."""
        while not self.warm():
            time.sleep(every_s)

    def wake(self, idle_s: float = 480.0) -> None:
        """Called when the panel or overlay opens. A server may sleep after some idle minutes and take ~5 s
        to wake, so if it has been quiet for a while, wake it now, before the first question arrives."""
        if time.monotonic() - getattr(self, "last_ok", float("-inf")) < idle_s or getattr(self, "_waking", False):
            return
        self._waking = True
        def run():
            try: self.warm()
            finally: self._waking = False
        threading.Thread(target=run, daemon=True, name="hotkeys-wake").start()

    def reload(self, keymap: dict) -> None:
        with self._lock:
            self._install(keymap)
        if self.warmed:  # never load a model just because a shortcut changed
            threading.Thread(target=self.warm, daemon=True,
                             name="hotkeys-warm").start()


# --- Workspace context ----------------------------------------------------------


def apps_for_windows(apps_table: dict, windows: list,
                     descendants: dict) -> list:
    """App ids open on the current workspace: omarchy first, then apps_table
    order, no duplicates."""
    result = ["omarchy"]
    classes = [str(window.get("class") or "") for window in windows]
    procs = [set(descendants.get(window.get("pid")) or []) for window in windows]
    for app_id, meta in (apps_table or {}).items():
        if app_id == "omarchy":
            continue
        match = (meta or {}).get("match") or {}
        hit = False
        for pattern in match.get("class") or []:
            try:
                compiled = re.compile(pattern)
            except re.error:
                continue
            if any(compiled.search(wclass) for wclass in classes):
                hit = True
                break
        if not hit:
            names = match.get("process") or []
            if any(name in procs_names for name in names for procs_names in procs):
                hit = True
        if hit:
            result.append(app_id)
    return result


def process_descendants(pid: int) -> list:
    """comm names of every process below ``pid``, read from /proc/*/stat."""
    try:
        children = {}
        names = {}
        for stat_path in Path("/proc").glob("[0-9]*/stat"):
            try:
                text = stat_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            open_paren = text.find("(")
            close_paren = text.rfind(")")
            if open_paren < 0 or close_paren <= open_paren:
                continue
            comm = text[open_paren + 1:close_paren]
            rest = text[close_paren + 1:].split()
            if len(rest) < 2:
                continue
            try:
                ppid = int(rest[1])
                number = int(stat_path.parent.name)
            except ValueError:
                continue
            names[number] = comm
            children.setdefault(ppid, []).append(number)
        found = []
        seen = {pid}
        stack = list(children.get(pid, []))
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            found.append(names.get(current, ""))
            stack.extend(children.get(current, []))
        return [name for name in found if name]
    except Exception:
        return []


def _hyprctl_json(args: list) -> dict:
    completed = subprocess.run(args, capture_output=True, text=True,
                               timeout=2)
    if completed.returncode != 0:
        raise RuntimeError(f"{args[0]} failed: {completed.stderr.strip()}")
    return json.loads(completed.stdout)


def current_context(keymap: dict) -> dict:
    """Workspace id, apps open on it, and their entries."""
    apps_table = keymap.get("apps", {})
    workspace = -1
    windows = []
    try:
        active = _hyprctl_json(["hyprctl", "activeworkspace", "-j"])
        workspace = int(active["id"])
        clients = _hyprctl_json(["hyprctl", "clients", "-j"])
        windows = [window for window in clients
                   if (window.get("workspace") or {}).get("id") == workspace]
    except Exception:
        workspace = -1
        windows = []

    pids = {window.get("pid") for window in windows
            if window.get("pid") is not None}
    descendants = {pid: process_descendants(pid) for pid in pids}
    app_ids = apps_for_windows(apps_table, windows, descendants)

    apps = [{"app": app_id,
             "name": (apps_table.get(app_id) or {}).get("name", app_id)}
            for app_id in app_ids]
    entries = [entry for entry in keymap.get("entries", [])
               if entry.get("app") in app_ids]
    # 2 is real full screen (Super+F); 1 is only maximized.
    fullscreen = any(window.get("fullscreen") == 2 for window in windows)
    game = any(str(window.get("class") or "").startswith("steam_app_")
               for window in windows)
    return {"workspace": workspace, "apps": apps, "entries": entries,
            "fullscreen": fullscreen, "game": game}


def chosen_model(path) -> tuple | None:
    """The model picked in the settings panel: ("off",), (url, name), or None for automatic."""
    try:
        model = json.loads(Path(path).read_text(encoding="utf-8")).get("model")
    except (OSError, ValueError, AttributeError):
        return None
    if model == "off":
        return ("off",)
    if isinstance(model, dict) and model.get("url") and model.get("name"):
        return (str(model["url"]), str(model["name"]))
    return None


# --- HTTP server --------------------------------------------------------------------


class DaemonState:
    """What the HTTP handlers touch: the searcher and the keymap path."""

    def __init__(self, searcher: Searcher, keymap_path, store=None,
                 eager: bool = True, model_locked: bool = False,
                 choice=lambda: None):
        self.searcher = searcher
        self.model_locked = model_locked  # set in model.env, not in the panel
        self.choice = choice
        self.keymap_path = Path(keymap_path)
        self.store = store
        # True: keep the model warm, also when the cheat sheet opens. False: wait
        # until the search opens, so holding Super never loads a large model.
        self.eager = eager
        # One reload at a time; a second request while one runs gets 409.
        self.reload_lock = threading.Lock()

    def reload(self) -> dict:
        package_root = Path(__file__).resolve().parent.parent
        env = dict(os.environ)
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = (f"{package_root}{os.pathsep}{existing}"
                             if existing else str(package_root))
        completed = subprocess.run(
            [sys.executable, "-m", "hotkeys.collect",
             "--out", str(self.keymap_path)],
            capture_output=True, text=True, timeout=120, env=env)
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip()
            # The detail goes to the service log (journalctl), never to the HTTP client.
            print(f"collector failed: {detail}", file=sys.stderr, flush=True)
            raise RuntimeError("collector failed")
        keymap = json.loads(self.keymap_path.read_text(encoding="utf-8"))
        self.searcher.reload(keymap)
        if self.store is not None:
            self.store.set_keymap(keymap)
        return {"ok": True, "entries": len(keymap.get("entries", []))}


# Origins the Omarchy shell (QML) might send; a web browser never sends these.
# Browsers send http(s)://..., an extension scheme, or "null".
_LOCAL_ORIGIN_PREFIXES = ("file://", "qrc:")


class _Handler(BaseHTTPRequestHandler):
    server_version = "rob-hotkeys/1"

    def _allowed(self) -> bool:
        """Only local, non-browser clients: no web Origin, and Host is this loopback port.

        Blocks web pages (cross-origin reads, and DNS rebinding, where the Host
        header names the attacker's domain) from using the daemon.
        """
        origin = self.headers.get("Origin")
        if origin is not None and not origin.startswith(_LOCAL_ORIGIN_PREFIXES):
            return False
        port = self.server.server_address[1]
        host = (self.headers.get("Host") or "").strip().lower()
        return host in (f"127.0.0.1:{port}", f"localhost:{port}")

    def log_message(self, fmt, *args):
        pass

    def _send(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def _params(self):
        split = urllib.parse.urlsplit(self.path)
        qs = urllib.parse.parse_qs(split.query)
        query = (qs.get("q") or [""])[0]
        raw_apps = (qs.get("apps") or [""])[0]
        apps = [name for name in raw_apps.split(",") if name] or None
        # Optional per-search wait for the model, clamped to 0.2..30 s.
        # Absent or invalid -> None (the Searcher's default).
        deadline = None
        try:
            deadline = min(30.0, max(0.2, float((qs.get("deadline") or [""])[0])))
        except ValueError:
            deadline = None
        return split.path, query, apps, deadline

    def do_GET(self):
        if not self._allowed():
            self._send({"error": "forbidden"}, 403)
            return
        path, query, apps, deadline = self._params()
        state = self.server.daemon_state
        try:
            if path == "/health":
                self._send({"ok": True,
                            "entries": state.searcher.entry_count,
                            "warm": state.searcher.warmed,
                            "model": state.searcher.model_info()})
            elif path == "/words":
                usage = None
                if state.store is not None:
                    state.store.refresh()
                    usage = state.store.counts()
                ids = word_search(state.searcher.entries, query, apps=apps,
                                  apps_names=state.searcher.apps_names,
                                  usage=usage)
                self._send({"query": query, "ids": ids})
            elif path == "/search":
                self._send(state.searcher.search(query, apps,
                                                 deadline_s=deadline))
            elif path == "/context":
                if state.eager or "wake=1" in self.path:
                    state.searcher.wake()
                self._send(current_context(state.searcher.keymap))
            elif path == "/keymap":
                self._send(state.searcher.keymap)
            elif path == "/models":  # asks every server, so only on request
                self._send({"models": list_models()})
            elif path == "/model":
                self._send({"using": state.searcher.model_info(),
                            "off": state.choice() == ("off",),
                            "locked": state.model_locked})
            elif path == "/usage":
                store = state.store
                if store is not None:
                    store.refresh()
                    counts = store.counts()
                    total = store.total()
                    since = store.since()
                else:
                    counts, total, since = {}, 0, None
                top = sorted(counts, key=lambda i: (-counts[i], i))[:20]
                self._send({"counts": {str(k): v for k, v in counts.items()},
                            "total": total, "since": since, "top": top})
            else:
                self._send({"error": "not found"}, 404)
        except Exception as error:
            self._send({"error": str(error)}, 500)

    def do_POST(self):
        if not self._allowed():
            self._send({"error": "forbidden"}, 403)
            return
        path, _query, _apps, _deadline = self._params()
        state = self.server.daemon_state
        if path == "/usage/reset":
            if state.store is not None:
                state.store.clear()
            self._send({"ok": True})
            return
        if path != "/reload":
            self._send({"error": "not found"}, 404)
            return
        if not state.reload_lock.acquire(blocking=False):
            self._send({"error": "reload already running"}, 409)
            return
        try:
            self._send(state.reload())
        except Exception as error:
            print(f"reload failed: {error}", file=sys.stderr, flush=True)
            self._send({"error": "reload failed"}, 500)
        finally:
            state.reload_lock.release()


def make_server(state: DaemonState, port: int = 18111) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    server.daemon_state = state
    return server


def _default_keymap_path() -> Path:
    return Path.home() / ".cache" / "rob-hotkeys" / "keymap.json"


def _default_usage_log_path() -> Path:
    return Path.home() / ".local" / "state" / "rob-hotkeys" / "usage.log"


def _default_settings_path() -> Path:
    return Path.home() / ".config" / "rob-hotkeys" / "settings.json"


def _run_collector(out_path: Path) -> None:
    package_root = Path(__file__).resolve().parent.parent
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (f"{package_root}{os.pathsep}{existing}"
                         if existing else str(package_root))
    completed = subprocess.run(
        [sys.executable, "-m", "hotkeys.collect", "--out", str(out_path)],
        capture_output=True, text=True, timeout=120, env=env)
    if completed.returncode != 0:
        raise RuntimeError(
            f"collector failed: {(completed.stderr or completed.stdout).strip()}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="hotkeys.daemon",
        description="Hotkey search daemon for the Omarchy shell plugin.",
    )
    parser.add_argument("--port", type=int, default=18111)
    parser.add_argument("--keymap", default=str(_default_keymap_path()),
                        help="keymap path (default: %(default)s)")
    parser.add_argument("--model-url", "--extensa", dest="model_url",
                        default=os.environ.get("HOTKEYS_MODEL_URL") or None,
                        help="model server address (default: look for one)")
    parser.add_argument("--model", default=os.environ.get("HOTKEYS_MODEL") or None,
                        help="model name (default: pick one)")
    parser.add_argument("--usage-log", default=str(_default_usage_log_path()),
                        help="usage log path (default: %(default)s)")
    parser.add_argument("--settings", default=str(_default_settings_path()),
                        help="settings written by the panel (default: %(default)s)")
    args = parser.parse_args(argv)

    keymap_path = Path(args.keymap)
    if not keymap_path.exists():
        keymap_path.parent.mkdir(parents=True, exist_ok=True)
        _run_collector(keymap_path)
    keymap = json.loads(keymap_path.read_text(encoding="utf-8"))

    store = UsageStore(args.usage_log, keymap)
    key = os.environ.get("HOTKEYS_MODEL_KEY") or None
    locked = bool(args.model_url or args.model)

    def choice():
        return None if locked else chosen_model(args.settings)

    def find():
        picked = choice()
        if picked == ("off",):
            return None
        return (find_server(*picked) if picked
                else find_server(args.model_url, args.model, key))

    client = AutoClient(
        lambda s: QwenClient(s.url, s.model, s.api, s.key, s.context),
        find=find, choice=choice)
    searcher = Searcher(keymap, client, usage_store=store)
    state = DaemonState(searcher, keymap_path, store=store,
                        eager=args.model_url is not None,
                        model_locked=locked, choice=choice)
    server = make_server(state, port=args.port)

    def handle_signal(signum, frame):
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    if state.eager:  # a server the user named is kept ready; one we find is not
        threading.Thread(target=searcher.warm_until_ready, daemon=True,
                         name="hotkeys-warm").start()
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())