// Unit tests for plugin/rob.hotkeys/Api.js.
// Api.js starts with the QML line ".pragma library", so plain Node cannot import it:
// we read the file, drop that first line, and run the rest in a fresh vm context.
import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import vm from "node:vm"
import path from "node:path"
import { fileURLToPath } from "node:url"

function loadApi() {
  const file = fileURLToPath(new URL("../../plugin/rob.hotkeys/Api.js", import.meta.url))
  const lines = fs.readFileSync(file, "utf8").split("\n")
  assert.equal(lines[0], ".pragma library", "Api.js is expected to start with the .pragma library line")
  const code = lines.slice(1).join("\n")
  const ctx = vm.createContext({})
  vm.runInContext(code, ctx)
  return ctx
}

const api = loadApi()

// Values returned by the vm context have foreign-realm prototypes; normalize with a JSON round-trip
// so deepStrictEqual compares plain host-realm structures.
function plain(v) { return JSON.parse(JSON.stringify(v)) }

test("keyName: named keys", () => {
  assert.equal(api.keyName("SUPER"), "Super")
  assert.equal(api.keyName("RETURN"), "Enter")
  assert.equal(api.keyName("COMMA"), ",")
})

test("keyName: arrows", () => {
  assert.equal(api.keyName("LEFT"), "←")
  assert.equal(api.keyName("RIGHT"), "→")
  assert.equal(api.keyName("UP"), "↑")
  assert.equal(api.keyName("DOWN"), "↓")
  assert.equal(api.keyName("ARROW_LEFT"), "←")
  assert.equal(api.keyName("ARROW_DOWN"), "↓")
})

test("keyName: media keys, known and unknown", () => {
  assert.equal(api.keyName("XF86AUDIORAISEVOLUME"), "Volume up key")
  assert.equal(api.keyName("XF86FOO"), "Media key")
})

test("keyName: mouse wheel", () => {
  assert.equal(api.keyName("MOUSE_UP"), "Wheel up")
  assert.equal(api.keyName("MOUSE_DOWN"), "Wheel down")
})

test("keyName: single character unchanged", () => {
  assert.equal(api.keyName("a"), "a")
  assert.equal(api.keyName("7"), "7")
})

test("keyName: unknown words", () => {
  assert.equal(api.keyName("F11"), "F11")
  assert.equal(api.keyName("INSERT"), "Insert")
})

test("caps: one chord", () => {
  assert.deepStrictEqual(plain(api.caps("CTRL + SPACE")), [["Ctrl", "Space"]])
})

test("caps: sequence with ' then '", () => {
  assert.deepStrictEqual(plain(api.caps("CTRL + SPACE then SHIFT + P")), [["Ctrl", "Space"], ["Shift", "P"]])
})

test("caps: each key mapped through keyName", () => {
  assert.deepStrictEqual(plain(api.caps("SUPER + RETURN then COMMA")), [["Super", "Enter"], [","]])
})

test("query: builds ?q=...&apps=...", () => {
  assert.equal(api.query({ q: "term", apps: "firefox" }), "?q=term&apps=firefox")
})

test("query: URL-encodes values", () => {
  assert.equal(api.query({ q: "a b&c=d" }), "?q=a%20b%26c%3Dd")
})

test("query: skips undefined and empty values", () => {
  assert.equal(api.query({ q: "x", apps: undefined, category: "" }), "?q=x")
})

test("query: empty object gives empty string", () => {
  assert.equal(api.query({}), "")
})

function entry(over) {
  return Object.assign({ id: "id1", app: "app", category: "cat", collisions: [], source: "src" }, over)
}

test("collapse: three rows differing by one trailing number fold into one", () => {
  const rows = [1, 2, 3].map((n, i) =>
    entry({ id: "id" + n, combo: "SUPER+W " + n, action: "Switch to workspace " + n }))
  const out = api.collapse(rows)
  assert.equal(out.length, 1)
  assert.equal(out[0].id, "id1")                       // keeps the first row's id
  assert.equal(out[0].combo, "SUPER+W 1…3")            // range in the combo
  assert.equal(out[0].action, "Switch to workspace 1–3") // range in the action
})

test("collapse: two rows stay separate", () => {
  const rows = [1, 2].map(n => entry({ combo: "SUPER+W " + n, action: "Switch to workspace " + n }))
  const out = api.collapse(rows)
  assert.equal(out.length, 2)
  assert.equal(out[0].combo, "SUPER+W 1")
  assert.equal(out[1].combo, "SUPER+W 2")
})

test("collapse: rows from different apps never fold together", () => {
  const rows = [
    entry({ app: "a", combo: "SUPER+W 1", action: "Switch to workspace 1" }),
    entry({ app: "b", combo: "SUPER+W 2", action: "Switch to workspace 2" }),
    entry({ app: "c", combo: "SUPER+W 3", action: "Switch to workspace 3" })
  ]
  const out = api.collapse(rows)
  assert.equal(out.length, 3)
  assert.deepStrictEqual(plain(out.map(e => e.app)), ["a", "b", "c"])
})

test("collapse: rows whose clash reasons follow the same pattern fold", () => {
  const rows = [1, 2, 3].map(n =>
    entry({ id: "id" + n, combo: "SUPER+F" + n, action: "Focus window " + n,
            collisions: [{ id: "c" + n, reason: "Clashes with app X on workspace " + n }] }))
  const out = api.collapse(rows)
  assert.equal(out.length, 1)
  assert.equal(out[0].collisions.length, 1)
  assert.equal(out[0].collisions[0].reason, "Clashes with app X on workspace 1–3")
  assert.equal(out[0].collisions[0].id, "c1")
})

test("collapse: row order otherwise unchanged", () => {
  const rows = [
    entry({ id: "a", combo: "SUPER+Q", action: "Close window" }),
    entry({ id: "b", combo: "SUPER+W 1", action: "Switch to workspace 1" }),
    entry({ id: "c", combo: "SUPER+E", action: "Show files" }),
    entry({ id: "d", combo: "SUPER+W 2", action: "Switch to workspace 2" }),
    entry({ id: "e", combo: "SUPER+W 3", action: "Switch to workspace 3" })
  ]
  const out = api.collapse(rows)
  assert.equal(out.length, 3)
  assert.deepStrictEqual(plain(out.map(e => e.id)), ["a", "b", "c"])
  assert.equal(out[0], rows[0]) // untouched rows pass through as the same objects
  assert.equal(out[2], rows[2])
})

test("collapse: input array not modified", () => {
  const rows = [1, 2, 3].map(n =>
    entry({ id: "id" + n, combo: "SUPER+W " + n, action: "Switch to workspace " + n }))
  const before = JSON.parse(JSON.stringify(rows))
  api.collapse(rows)
  assert.deepEqual(rows, before)
})