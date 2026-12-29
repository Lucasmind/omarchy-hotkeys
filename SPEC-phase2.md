# Task: hotkey search daemon (`hotkeys/daemon.py`)

## Goal
A small local HTTP daemon. The Omarchy shell plugin calls it on every pause in typing, and it answers "which keys match what I'm typing?" fast:
- **Word matches** come back instantly, with no model.
- **Qwen4** (the local Extensa server, OpenAI-compatible, at `http://127.0.0.1:18101`) ranks the keys in about 0.3 s, using a fixed prompt prefix that Extensa keeps cached.

The daemon also tells the plugin which apps are open on the current workspace, for the context overlay. It reads `keymap.json`, written by `hotkeys/collect.py` (phase 1, already done; read it for the entry shape).

## Where
- Create `hotkeys/daemon.py` and `tests/test_daemon.py`.
- Read first: `hotkeys/collect.py`, `SPEC-phase1.md` (entry and `apps` shapes) and `DESIGN.md`.
- Python 3 standard library only. Do not change `collect.py` or the fixtures.

## Interface (exact names; the plugin relies on them)

### `numbered_lines(keymap: dict) -> str`
- One line per entry, in id order, joined with `"\n"`.
- Line format: `f"{id}: {combo} → {action}"`. For entries whose app is not `"omarchy"`, put the app tag before the combo: `f"{id}: [{app_name}] {combo} → {action}"`. `app_name` comes from `keymap["apps"]`.
- Entries with collisions get the suffix `f"  (clash: {first collision reason})"`.

### `SYSTEM_PROMPT_HEAD`, a module constant, exactly:
```
You find keyboard shortcuts on this Linux desktop (Omarchy/Hyprland) and its apps. Below is the numbered list of every shortcut. The user's question may be unfinished because they are still typing: guess what they are asking for. Reply with ONLY the numbers of the best matching lines, best first, at most 5, comma-separated. No other text.

```
The system prompt is `SYSTEM_PROMPT_HEAD + numbered_lines(keymap)`. It must be byte-identical between requests, or Extensa's prompt cache misses. Build it once per keymap load.

### `word_search(entries: list[dict], query: str, limit: int = 5, apps: list[str] | None = None) -> list[int]`
- Tokens: the lowercase runs of letters and digits in the query.
- An entry's words are the lowercase letter and digit runs of its `action`, its `combo` and its app name (pass `apps_names: dict` through an internal helper, or match on the `app` id).
- For each query token, score each entry: 3 if the token equals one of the entry's words, else 2 if one of its words starts with the token, else 1 if the token is a substring of its action, else 0. The token score is the best of these, and the entry's score is the sum over tokens.
- The **last** query token may be unfinished, so for it, "starts with" counts 3, the same as equal.
- When `apps` is given, entries whose `app` is in `apps` get +1 if their score is above 0.
- Return the ids with a score above 0, best first. Break ties by shorter `action`, then lower id. Return at most `limit`. An empty query gives `[]`.

### `parse_ids(text: str, valid: set[int], limit: int = 5) -> list[int]`
The integers that appear in `text`, in order, keeping only those in `valid`, without duplicates, at most `limit`. `"48, 58,42"` gives `[48, 58, 42]`; `"I think 3 or 999"` with `valid={3}` gives `[3]`.

### `class QwenClient`
- `__init__(self, base_url: str = "http://127.0.0.1:18101", model: str = "local")`
- `ask(self, system: str, question: str, deadline_s: float) -> str` sends one streaming request (`stream: true`) to `POST {base_url}/v1/chat/completions` with this body:
  ```json
  {"model": model, "stream": true, "max_tokens": 24, "temperature": 0, "reasoning_effort": "off",
   "messages": [{"role": "system", "content": system}, {"role": "user", "content": question}]}
  ```
  - It reads the server-sent events, joining every `choices[0].delta.content`, until `data: [DONE]`. It returns the joined text.
  - Raise `TimeoutError` if `deadline_s` passes before the reply is complete.
  - Raise `ConnectionError` if the server can't be reached or answers with an error.
  - Raise `InterruptedError` if `cancel()` was called during the request.
- `cancel(self) -> None` may be called from another thread. It closes the in-flight connection, so Extensa drops the request, and makes that `ask` raise `InterruptedError`.
- Use `http.client`, with one connection per request.

### `class Searcher`
- `__init__(self, keymap: dict, client: QwenClient, deadline_s: float = 0.6)`
- `search(self, query: str, apps: list[str] | None = None) -> dict`, thread-safe. **Latest query wins:** each call takes a new sequence number and cancels any in-flight Qwen request from an older call.
  - Compute `words = word_search(...)`.
  - Ask Qwen with the cached system prompt. The question is `query`. When `apps` is given, the question becomes `f"(Open apps: {', '.join(app names)}) {query}"`.
  - Return one of these dicts. All of them include `"query"` and `"ms"` (int milliseconds for the whole call).
    - **Qwen answered with at least one valid id:** `{"query": q, "ids": [...], "source": "qwen", "words": words, "ms": int}`
    - **Superseded by a newer call** (`InterruptedError`, or a newer sequence number when it finished): `{"query": q, "stale": true, "ms": int}`
    - **Timeout:** `{"query": q, "ids": words, "source": "words", "note": "model busy", "words": words, "ms": int}`
    - **Connection error:** the same, with `"note": "model offline"`.
    - **Qwen answered but with no valid ids:** the same, with `"note": "no model match"`.
- `warm(self) -> bool` sends the system prompt with question `"warm up"` and `deadline_s = 120`, ignoring the answer. Returns True on success. This is how the prefix gets into Extensa's cache.
- `reload(self, keymap: dict) -> None` swaps in a new keymap, rebuilds the system prompt and calls `warm()` in a background thread.

### Context: `apps_for_windows(apps_table: dict, windows: list[dict], descendants: dict[int, list[str]]) -> list[str]`
- `windows` are `hyprctl clients -j` objects that have at least `class` and `pid`.
- `descendants` maps a window's pid to the process names under it.
- Return app ids in this order:
  - `"omarchy"` always comes first.
  - Then, in `apps_table` order, every app whose `match.class` regexes (`re.search`) match a window's class, or whose `match.process` names appear in a window's descendants.
  - No duplicates.

### `process_descendants(pid: int) -> list[str]`
The `comm` names of every process below `pid`, read from `/proc/*/stat`. The ppid is field 4, and comm is in parentheses. Return `[]` on any error.

### `current_context(keymap: dict) -> dict`
- Runs `hyprctl activeworkspace -j` and `hyprctl clients -j`, with a 2 s timeout each, and keeps the windows on the active workspace id.
- Returns `{"workspace": int, "apps": [{"app": id, "name": name}, ...], "entries": [entries whose app is in the app list]}`.
- If hyprctl fails, it returns workspace `-1` and only omarchy.

### HTTP API, `python3 -m hotkeys.daemon [--port 18111] [--keymap PATH] [--extensa URL]`
The default keymap path is `~/.cache/rob-hotkeys/keymap.json`. The daemon binds to `127.0.0.1` only and uses `ThreadingHTTPServer`. All responses are JSON with `Content-Type: application/json` and the header `Access-Control-Allow-Origin: *`.

| Endpoint | Response |
|---|---|
| `GET /health` | `{"ok": true, "entries": N, "warm": bool}` |
| `GET /words?q=...&apps=a,b` | `{"query": q, "ids": word_search(...)}`. Must answer in under 5 ms; no network. |
| `GET /search?q=...&apps=a,b` | `Searcher.search(q, apps)` |
| `GET /context` | `current_context(keymap)` |
| `GET /keymap` | the whole keymap JSON, so the plugin can map ids to entries |
| `POST /reload` | re-runs `python3 -m hotkeys.collect` (same `--out` path), reloads, returns `{"ok": true, "entries": N}` |
| anything else | 404, `{"error": "not found"}` |

- Read `q` and `apps` with `urllib.parse.parse_qs`. An empty `apps` means None.
- **Startup:** load the keymap. If it is missing, run the collector first. Start `warm()` in the background, then serve.
- **Shutdown:** stop cleanly on SIGTERM and SIGINT.

## Tests (`tests/test_daemon.py`, unittest, no network except 127.0.0.1)
- `numbered_lines` on a tiny keymap: the tag, arrow and clash suffix formats.
- `word_search`: an exact word beats a prefix; a partial last word ("scr" finds "Screenshot"); the apps boost; ties; the limit; empty input.
- `parse_ids`: the examples above.
- `apps_for_windows`: a class match, a process match (herdr), omarchy first, no duplicates.
- **`QwenClient` and `Searcher` against a fake Extensa:** a `ThreadingHTTPServer` in the test that streams SSE chunks (`data: {"choices":[{"delta":{"content":"12, 3"}}]}` then `data: [DONE]`) after a configurable delay. Check:
  - the "qwen" result;
  - the timeout fallback (fake delay 2 s, deadline 0.3 s, so `source == "words"` and `note == "model busy"`);
  - the offline fallback (nothing listening on the port);
  - **latest wins:** start search A against a slow fake in a thread, then search B, and check that A returns `stale` and B returns a result.
- **A daemon test:** start it on a free port with a fixture keymap built by `collect.build_keymap` from `tests/fixtures`, pointed at the fake Extensa. Hit `/health`, `/words`, `/search` and `/keymap`.
- Run: `cd ~/Projects/omarchy-hotkeys && python3 -m unittest discover -s tests -v`. The phase 1 tests must still pass.

## Done means
All tests pass, including phase 1's. Then list the files you changed and say DONE. Do not start the daemon against the real Extensa server; Claude will run the live latency test.
