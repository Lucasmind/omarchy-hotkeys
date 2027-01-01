-- install/hypr-usage.lua against a stand-in for Hyprland. Run by tests/test_install.py with HOME set to an empty folder.
local HOME, root = os.getenv("HOME"), arg[1]
local function write(path, text) local f = assert(io.open(HOME .. path, "w")); f:write(text); f:close() end
local function read(path) local f = io.open(HOME .. path, "r"); if not f then return "" end; local t = f:read("*a"); f:close(); return t end
local LOG = "/.local/state/rob-hotkeys/usage.log"

local sent, hooks, timers, cursor, clock = {}, {}, {}, { x = 0, y = 0 }, 0
hl = {
  exec_cmd = function(cmd) sent[#sent + 1] = cmd:match("(%S+)$") end,
  on = function(name, fn) hooks[name] = fn end,
  get_active_window = function() return { class = "term" } end,
  get_cursor_pos = function() return { x = cursor.x, y = cursor.y } end,
  timer = function(fn, opts)
    local t = { fn = fn, repeats = opts.type == "repeat", on = true }
    function t:set_enabled(v) self.on = v end
    timers[#timers + 1] = t
    return t
  end,
}
local function tick_pointer() for _, t in ipairs(timers) do if t.repeats and t.on then t.fn() end end end
local function held_long() for _, t in ipairs(timers) do if not t.repeats then t.fn() end end end
local function load_it(keys)
  write("/.cache/rob-hotkeys/keys.txt", keys or "")
  rob_hotkeys, sent, timers = nil, {}, {}
  os.remove(HOME .. LOG)
  dofile(root .. "/install/hypr-usage.lua")
end
local function key(code, state) clock = clock + 500; hooks["input.keyboard.key"](code + 8, clock, state) end
local function chord(...)
  local codes = { ... }
  for _, c in ipairs(codes) do key(c, 1) end
  for i = #codes, 1, -1 do key(codes[i], 0) end
end
local function logged() local out = {}; for c in read(LOG):gmatch("\t([^\t\n]+)\n") do out[#out + 1] = c end; return table.concat(out, "; ") end
local function expect(what, got, want) if got ~= want then error(what .. "\n  want: " .. want .. "\n  got:  " .. got, 2) end end
local function calls() return table.concat(sent, " ") end

write("/.cache/rob-hotkeys/combos.txt", "SUPER + W\nSUPER + Z\nSUPER + Y\nSUPER + 6\nSUPER + MINUS\nPRINT\n")
local SUPER, W, Y, SIX, SHIFT = 125, 17, 21, 7, 42

load_it()
chord(SUPER, W); chord(W); chord(99)
expect("only known shortcuts are written", logged(), "SUPER + W; PRINT")
write("/.config/rob-hotkeys/settings.json", '{\n  "learning": false\n}\n')
chord(SUPER, Y)
expect("nothing is written when counting is off", logged(), "SUPER + W; PRINT")
write("/.config/rob-hotkeys/settings.json", '{\n  "learning": true\n}\n')
chord(SUPER, Y)
expect("and again when it is back on", logged(), "SUPER + W; PRINT; SUPER + Y")

load_it("21\tZ\n44\tY\n53\tMINUS\n"); chord(SUPER, Y); chord(SUPER, 53)
expect("German: the key right of T is Z, and its minus is not Omarchy's", logged(), "SUPER + Z")
load_it("7\tMINUS\n"); chord(SUPER, SIX)
expect("French: Super+6 is not Super+minus", logged(), "SUPER + 6")

load_it()
rob_hotkeys.super_press(); key(W, 1); key(Y, 1); rob_hotkeys.super_release()
expect("a shortcut hides the sheet, once", calls(), "holdStart holdCancel holdEnd")
sent = {}
rob_hotkeys.super_press(); key(SHIFT, 1); key(SHIFT, 0); rob_hotkeys.super_release()
expect("Shift narrows it instead", calls(), "holdStart shiftStart shiftEnd holdEnd")
sent = {}
rob_hotkeys.super_press(); cursor.x = 5; tick_pointer(); expect("a small move is fine", calls(), "holdStart")
cursor.x = 40; tick_pointer(); tick_pointer(); held_long(); rob_hotkeys.super_release(); tick_pointer()
expect("dragging hides it", calls(), "holdStart holdCancel holdEnd")
sent = {}
hooks["workspace.active"]()
rob_hotkeys.super_press(); hooks["workspace.active"](); held_long(); rob_hotkeys.super_release()
expect("so does switching workspace, only while Super is held", calls(), "holdStart holdCancel holdEnd")
load_it()
for _ = 1, 2 do rob_hotkeys.super_press(); rob_hotkeys.super_release() end
expect("two taps", calls(), "holdStart holdEnd holdStart holdEnd doubleTap")
print("ok")
