# Task: unit tests for the plugin's JavaScript helpers (`plugin/rob.hotkeys/Api.js`)

## Goal
`Api.js` is shared by the search panel and the cheat-sheet overlay. It has no tests. Add them, without changing `Api.js`
(if a test shows a real bug, stop and describe it instead of fixing it).

## How to load it
`Api.js` starts with the QML line `.pragma library`, so plain Node cannot import it. In the test, read the file, drop that first
line, and run the rest with `node:vm` in a fresh context (`vm.createContext({})`, `vm.runInContext(code, ctx)`); the functions
are then properties of `ctx`. `XMLHttpRequest` is not needed for these tests (do not test `get`).

## Where
- `tests/js/api.test.mjs`, using only `node:test`, `node:assert/strict`, `node:fs`, `node:vm`, `node:path`, `node:url`.
- `tests/test_js.py`: a unittest that runs `node --test tests/js/` from the project root (subprocess, 60 s timeout) and fails
  with node's output if the exit code is not 0. Skip the test (`unittest.skipUnless`) when `node` is not on PATH.

## What to cover (read Api.js for exact behavior; these are the cases that matter)
- `keyName`: a named key (`"SUPER"` -> `"Super"`, `"RETURN"` -> `"Enter"`, `"COMMA"` -> `","`), arrows, a known media key
  (`"XF86AUDIORAISEVOLUME"`) and an unknown one (`"XF86FOO"` -> `"Media key"`), mouse wheel, a single character unchanged,
  and an unknown word (`"F11"` stays `"F11"`; `"INSERT"` becomes `"Insert"`).
- `caps`: one chord; a sequence with `" then "`; each key mapped through `keyName`.
- `query`: builds `?q=...&apps=...`, URL-encodes, skips undefined/empty values, empty object gives `""`.
- `collapse`:
  - three or more rows that differ only by one trailing number fold into one row with a range in the combo (`"…"`) and in the
    action (`"–"`), keeping the first row's id;
  - two such rows stay separate;
  - rows from different apps never fold together;
  - rows whose clash reasons follow the same pattern fold, and the folded row has one collision whose reason shows the range;
  - row order otherwise unchanged; input array not modified.

## Done means
`node --test tests/js/` passes and `python3 -m unittest discover -s tests` passes. List the files you changed and say DONE.
