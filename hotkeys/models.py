"""Find a model server on this machine for the hotkey search.

Looks, in order, at the address in HOTKEYS_MODEL_URL (or --model-url), a
running Omarchy local model (``omarchy models``), Ollama, LM Studio, and
other OpenAI-compatible servers on their usual ports. Unless an address is
given, only 127.0.0.1 is tried and Ollama's cloud models are skipped, so
nothing leaves the machine. Python standard library only.
"""

from __future__ import annotations

import http.client
import json
import subprocess
import threading
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Server", "find_server", "list_models", "AutoClient"]

OLLAMA_URL = "http://127.0.0.1:11434"
LM_STUDIO_URL = "http://127.0.0.1:1234"
# llama.cpp, vLLM, and the build machine's own engine.
OPENAI_URLS = ("http://127.0.0.1:8080", "http://127.0.0.1:8000",
               "http://127.0.0.1:18101")
OMARCHY_KEY = Path.home() / ".config" / "omarchy" / "agent-local" / "key"
# Smaller Ollama models did worse than plain word matching (README, "Which
# model"), so they are used only when named.
MIN_MODEL_BYTES = 5_000_000_000
# A server that starts on the first connection takes the call at once but answers
# only when its model is loaded.
STARTING_S = 45.0


@dataclass(frozen=True)
class Server:
    name: str               # shown in the log and in /health
    url: str                # without /v1
    model: str
    api: str = "openai"     # "openai" or "ollama" (its native /api/chat)
    key: str | None = None
    context: int = 0        # Ollama: context the model is loaded with, 0 if not loaded


def _get_json(url: str, key: str | None = None, timeout: float = 2.0):
    """The JSON at ``url``, or None on any failure."""
    parsed = urllib.parse.urlsplit(url)
    secure = parsed.scheme == "https"
    kind = http.client.HTTPSConnection if secure else http.client.HTTPConnection
    try:
        conn = kind(parsed.hostname, parsed.port, timeout=timeout)
        try:
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            conn.request("GET", parsed.path or "/", headers=headers)
            resp = conn.getresponse()
            return json.loads(resp.read()) if resp.status == 200 else None
        finally:
            conn.close()
    except (OSError, ValueError, http.client.HTTPException):
        return None


def _rows(data, field: str) -> list:
    rows = data.get(field) if isinstance(data, dict) else None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _is_embedding(name: str) -> bool:
    low = name.lower()
    return "embed" in low or "rerank" in low or "bge-" in low


def _ollama_sizes(url: str, cloud_ok: bool = False) -> dict:
    """Name -> bytes of the chat models an Ollama server has."""
    tags = _get_json(f"{url}/api/tags")
    local = {}
    for row in _rows(tags, "models"):
        name = str(row.get("name") or "")
        cloud = row.get("remote_host") or name.endswith(("-cloud", ":cloud"))
        caps = row.get("capabilities")
        chat = "completion" in caps if caps else not _is_embedding(name)
        if name and chat and (cloud_ok or not cloud):
            local[name] = int(row.get("size") or 0)
    return local


def _ollama(url: str, model: str | None, cloud_ok: bool = False) -> Server | None:
    """``model``, else one that is big enough: already in memory, or the smallest."""
    local = _ollama_sizes(url, cloud_ok)
    if not local:
        return None
    loaded = {str(r.get("name")): int(r.get("context_length") or 0)
              for r in _rows(_get_json(f"{url}/api/ps"), "models")}
    if model:
        name = model if model in local else f"{model}:latest"
        if name not in local:
            return None
    else:
        good = [n for n in local if local[n] >= MIN_MODEL_BYTES]
        if not good:
            return None
        name = min(good, key=lambda n: (n not in loaded, local[n]))
    return Server("Ollama", url, name, api="ollama", context=loaded.get(name, 0))


def _lm_studio_rows(url: str) -> list:
    return [r for r in _rows(_get_json(f"{url}/api/v0/models"), "data")
            if r.get("type") in ("llm", "vlm") and r.get("id")]


def _lm_studio(url: str, model: str | None) -> Server | None:
    rows = _lm_studio_rows(url)
    if model:
        rows = [r for r in rows if r["id"] == model]
    rows.sort(key=lambda r: r.get("state") != "loaded")
    return Server("LM Studio", url, str(rows[0]["id"])) if rows else None


def _openai(url: str, model: str | None, key: str | None = None,
            timeout: float = 2.0) -> Server | None:
    names = [str(r["id"]) for r in _rows(_get_json(f"{url}/v1/models", key, timeout), "data")
             if r.get("id")]
    if model:
        # A server may answer to more names than it lists.
        return Server("model server", url, model, key=key) if names else None
    names = [n for n in names if not _is_embedding(n)]
    return Server("model server", url, names[0], key=key) if names else None


def _omarchy_running(run=subprocess.run) -> list:
    """The text models started with ``omarchy models``, last used first."""
    try:
        done = run(["omarchy", "models", "status", "--json"],
                   capture_output=True, text=True, timeout=10)
        status = json.loads(done.stdout)
        key = OMARCHY_KEY.read_text(encoding="utf-8").strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    models = status.get("models") if isinstance(status, dict) else None
    if not isinstance(models, dict):
        return []
    running = []
    for recipe, row in models.items():
        url = str(row.get("endpoint") or "").removesuffix("/v1")
        if (row.get("unit") == "active" and row.get("kind", "text") == "text"
                and urllib.parse.urlsplit(url).hostname in ("127.0.0.1", "localhost")):
            running.append(Server("Omarchy local model", url, recipe, key=key))
    running.sort(key=lambda s: s.model != status.get("last"))
    return running


def _omarchy(model: str | None, run=subprocess.run) -> Server | None:
    return next((s for s in _omarchy_running(run) if model in (None, s.model)), None)


def list_models() -> list:
    """Every model on this machine the person could pick, for the settings panel."""
    found = [{"server": s.name, "url": s.url, "model": s.model}
             for s in _omarchy_running()]
    found += [{"server": "Ollama", "url": OLLAMA_URL, "model": name,
               "small": size < MIN_MODEL_BYTES}
              for name, size in sorted(_ollama_sizes(OLLAMA_URL).items())]
    found += [{"server": "LM Studio", "url": LM_STUDIO_URL, "model": str(r["id"])}
              for r in _lm_studio_rows(LM_STUDIO_URL)]
    for url in OPENAI_URLS:
        found += [{"server": "model server", "url": url, "model": str(r["id"])}
                  for r in _rows(_get_json(f"{url}/v1/models", None, STARTING_S), "data")
                  if r.get("id") and not _is_embedding(str(r["id"]))]
    return found


def find_server(url: str | None = None, model: str | None = None,
                key: str | None = None) -> Server | None:
    """The server to use, or None. ``url`` limits the search to that address."""
    if url:
        url = url.rstrip("/").removesuffix("/v1")
        return (_ollama(url, model, cloud_ok=bool(model))
                or _openai(url, model, key, STARTING_S)
                # An Omarchy model picked by address: it needs Omarchy's own key.
                or next((s for s in ([] if key else _omarchy_running())
                         if s.url == url and model in (None, s.model)), None))
    return (_omarchy(model) or _ollama(OLLAMA_URL, model)
            or _lm_studio(LM_STUDIO_URL, model)
            or next((s for s in (_openai(u, model) for u in OPENAI_URLS) if s), None)
            # Nobody answered fast. Ports with nothing on them refuse at once.
            or next((s for s in (_openai(u, model, None, STARTING_S)
                                 for u in OPENAI_URLS) if s), None))


class AutoClient:
    """Finds a server when it is first needed, and again after it goes away.

    Has the same ``ask`` and ``cancel`` as ``QwenClient``. Looking happens in
    the background: until it is done ``ask`` raises TimeoutError ("busy"), and
    ConnectionError ("offline") when nothing was found.
    """

    RETRY_S = 15.0

    def __init__(self, make_client, find=find_server, choice=lambda: None):
        """``choice()`` is what the person picked; when it changes, look again."""
        self._choice = choice
        self._chosen = choice()
        self._make_client = make_client
        self._find = find
        self._lock = threading.Lock()
        self._client = None
        self._done = threading.Event()
        self._looking = False
        self._looked_at = float("-inf")
        self.server = None

    def _look(self) -> None:
        while True:
            chosen, server = self._choice(), None
            try:
                server = self._find()
            except Exception as error:
                print(f"model: search failed: {error}", flush=True)
            if chosen == self._choice():
                break  # else the choice changed while looking
        with self._lock:
            self._chosen = chosen
            if server != self.server or self._looked_at == float("-inf"):
                print(f"model: using {server.name}, {server.model} at {server.url}"
                      if server else "model: no server found, word matching only",
                      flush=True)
            self.server = server
            self._client = self._make_client(server) if server else None
            self._looked_at = time.monotonic()
            self._looking = False
            self._done.set()

    def _current(self, wait_s: float):
        chosen = self._choice()
        with self._lock:
            if chosen != self._chosen:
                self._chosen, self._client, self.server = chosen, None, None
                self._looked_at = float("-inf")
            if self._client is not None:
                return self._client
            stale = time.monotonic() - self._looked_at >= self.RETRY_S
            if stale and not self._looking:
                self._looking = True
                self._done.clear()
                threading.Thread(target=self._look, daemon=True,
                                 name="hotkeys-find-model").start()
        if not self._done.wait(max(0.0, wait_s)):
            raise TimeoutError("still looking for a model server")
        with self._lock:
            client = self._client
        if client is None:
            raise ConnectionError("no model server found")
        return client

    def cancel(self) -> None:
        with self._lock:
            client = self._client
        if client is not None:
            client.cancel()

    def ask(self, system: str, question: str, deadline_s: float,
            cancellable: bool = True) -> str:
        start = time.monotonic()
        client = self._current(deadline_s)
        left = deadline_s - (time.monotonic() - start)
        try:
            return client.ask(system, question, left, cancellable=cancellable)
        except TimeoutError:
            raise
        except ConnectionError as error:
            print(f"model: {error}", flush=True)
            with self._lock:
                if self._client is client:  # look again on the next question
                    self._client = None
                    self._looked_at = time.monotonic() - self.RETRY_S
            raise
