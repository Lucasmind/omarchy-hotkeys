-- rob.hotkeys usage counter (phase 4). Loaded from ~/.config/hypr/bindings.lua.
--
-- Counts which keyboard shortcuts you use, so search and the cheat sheet can learn from it.
-- Privacy: it only ever writes a key combination that is already a known shortcut (listed in
-- ~/.cache/rob-hotkeys/combos.txt, written by the collector). A key without Super/Ctrl/Alt is only
-- recorded when it is a named special key (Print, media keys, Escape...) or the second step of a
-- prefix sequence (Herdr/tmux "Ctrl+Space then X"). Ordinary typing never matches, so it is never written.
--
-- "Count my shortcuts" in the settings panel turns the writing off (read from settings.json before every line).
--
-- Each line of ~/.local/state/rob-hotkeys/usage.log is: unix time <TAB> window class <TAB> combo

local HOME = os.getenv("HOME")
local COMBOS = HOME .. "/.cache/rob-hotkeys/combos.txt"
local LOG = HOME .. "/.local/state/rob-hotkeys/usage.log"
local SETTINGS = HOME .. "/.config/rob-hotkeys/settings.json"
local SEQUENCE_WINDOW_MS = 3000

-- Modifier evdev codes -> name, in the collector's order SUPER, CTRL, ALT, SHIFT.
local MODS = { [125] = "SUPER", [126] = "SUPER", [29] = "CTRL", [97] = "CTRL",
               [56] = "ALT", [100] = "ALT", [42] = "SHIFT", [54] = "SHIFT" }
local MOD_ORDER = { "SUPER", "CTRL", "ALT", "SHIFT" }

local KEYS = { [1] = "ESCAPE", [12] = "MINUS", [13] = "EQUAL", [14] = "BACKSPACE", [15] = "TAB", [26] = "BRACKETLEFT",
  [27] = "BRACKETRIGHT", [28] = "RETURN", [39] = "SEMICOLON", [40] = "APOSTROPHE", [41] = "GRAVE", [43] = "BACKSLASH",
  [51] = "COMMA", [52] = "PERIOD", [53] = "SLASH", [57] = "SPACE", [87] = "F11", [88] = "F12", [99] = "PRINT",
  [102] = "HOME", [103] = "UP", [104] = "PAGE_UP", [105] = "LEFT", [106] = "RIGHT", [107] = "END", [108] = "DOWN",
  [109] = "PAGE_DOWN", [110] = "INSERT", [111] = "DELETE", [113] = "XF86AUDIOMUTE", [114] = "XF86AUDIOLOWERVOLUME",
  [115] = "XF86AUDIORAISEVOLUME", [116] = "XF86POWEROFF", [140] = "XF86CALCULATOR", [161] = "XF86EJECT",
  [163] = "XF86AUDIONEXT", [164] = "XF86AUDIOPLAY", [165] = "XF86AUDIOPREV", [166] = "XF86AUDIOSTOP",
  [224] = "XF86MONBRIGHTNESSDOWN", [225] = "XF86MONBRIGHTNESSUP", [248] = "XF86AUDIOMICMUTE" }
for i, c in ipairs({ "1", "2", "3", "4", "5", "6", "7", "8", "9", "0" }) do KEYS[1 + i] = c end
for i, c in ipairs({ "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P" }) do KEYS[15 + i] = c end
for i, c in ipairs({ "A", "S", "D", "F", "G", "H", "J", "K", "L" }) do KEYS[29 + i] = c end
for i, c in ipairs({ "Z", "X", "C", "V", "B", "N", "M" }) do KEYS[43 + i] = c end
for i = 1, 10 do KEYS[58 + i] = "F" .. i end
for i = 13, 24 do KEYS[170 + i] = "F" .. i end   -- F13 = 183 ... F24 = 194 (F23 = Copilot key)

-- On other keyboard layouts the same key has another name (on a German one, 21 is Z). The collector lists them.
local LAYOUT = {}
do
  local f = io.open(HOME .. "/.cache/rob-hotkeys/keys.txt", "r")
  if f then
    for line in f:lines() do
      local code, name = line:match("^(%d+)\t(%S+)$")
      if code then LAYOUT[tonumber(code)] = name end
    end
    f:close()
  end
end
-- Omarchy binds these by position, and the keymap shows their US names.
local BY_POSITION, POSITION_NAME = {}, {}
for code = 2, 13 do BY_POSITION[code] = true end
for _, code in ipairs({ 26, 27, 41 }) do BY_POSITION[code] = true end
for code in pairs(BY_POSITION) do POSITION_NAME[KEYS[code]] = true end

-- Unmodified keys that may be recorded on their own: never letters, digits, punctuation, Space, Return, Tab, Backspace.
local function special(name)
  return #name > 1 and name ~= "SPACE" and name ~= "RETURN" and name ~= "TAB" and name ~= "BACKSPACE"
         and name ~= "MINUS" and name ~= "EQUAL" and name ~= "COMMA" and name ~= "PERIOD" and name ~= "SLASH"
         and name ~= "SEMICOLON" and name ~= "APOSTROPHE" and name ~= "GRAVE" and name ~= "BACKSLASH"
         and name ~= "BRACKETLEFT" and name ~= "BRACKETRIGHT"
end

local known = {}
local f = io.open(COMBOS, "r")
if f then
  for line in f:lines() do if line ~= "" then known[line] = true end end
  f:close()
end
os.execute("mkdir -p '" .. HOME .. "/.local/state/rob-hotkeys'")

local function counting()
  local f = io.open(SETTINGS, "r")
  if not f then return true end
  local text = f:read("*a")
  f:close()
  return not text:find('"learning"%s*:%s*false')
end

local held = {}            -- evdev code -> true for held modifiers

-- Double-tap Super opens the hotkey search (Rob, 2026-12-26). Hyprland does not report Super to the key hook below
-- (the Super-hold bind takes it), so the bind calls rob_hotkeys.super_press/super_release, and the hook only reports
-- other keys, which spoil a tap. A tap: Super down and up within TAP_MS with no other key; two taps within
-- DOUBLE_TAP_MS open the search.
local TAP_MS, DOUBLE_TAP_MS = 300, 400
local shift_on = false   -- Shift pressed while Super held (see super_event)
local tap = { gen = 0, down = false, long = false, clean = true, waiting = false, wait_gen = 0 }
rob_hotkeys = rob_hotkeys or {}

-- Once a shortcut is pressed, a window is dragged or the workspace changes, the sheet is in the way: hide it until
-- Super is let go.
local DRAG_PX = 12
local quiet, anchor, pointer = false, nil, nil
local function cursor()
  local ok, pos = pcall(hl.get_cursor_pos)
  return ok and pos or nil
end
local function suppress()
  if not tap.down or quiet then return end
  quiet = true
  if pointer then pointer:set_enabled(false) end
  hl.exec_cmd("omarchy-shell -q rob.hotkeys holdCancel")
end
pointer = hl.timer(function()
  local now = cursor()
  if anchor and now and (math.abs(now.x - anchor.x) > DRAG_PX or math.abs(now.y - anchor.y) > DRAG_PX) then suppress() end
end, { timeout = 50, type = "repeat" })
pointer:set_enabled(false)
hl.on("workspace.active", function() pcall(suppress) end)

function rob_hotkeys.super_press()
  quiet, anchor = false, cursor()
  pointer:set_enabled(true)
  hl.exec_cmd("omarchy-shell -q rob.hotkeys holdStart")
  tap.down, tap.clean, tap.long = true, true, false
  tap.gen = tap.gen + 1
  local g = tap.gen
  hl.timer(function() if g == tap.gen and tap.down then tap.long = true end end, { timeout = TAP_MS, type = "oneshot" })
end
function rob_hotkeys.super_release()
  hl.exec_cmd("omarchy-shell -q rob.hotkeys holdEnd")
  pointer:set_enabled(false)
  shift_on = false
  tap.down = false
  if not tap.clean or tap.long then tap.waiting = false; return end
  if tap.waiting then
    tap.waiting = false
    hl.exec_cmd("omarchy-shell -q rob.hotkeys doubleTap")
    return
  end
  tap.waiting = true
  tap.wait_gen = tap.wait_gen + 1
  local w = tap.wait_gen
  hl.timer(function() if w == tap.wait_gen then tap.waiting = false end end, { timeout = DOUBLE_TAP_MS, type = "oneshot" })
end
-- Shift while Super is held narrows the cheat sheet to Super+Shift keys. Done here, not with a "SUPER + Shift_L" bind:
-- Hyprland files that bind under Super+Shift, so pressing Shift with only Super held never matched it.
local function super_event(code, ms, state)
  if code == 42 or code == 54 then
    if state == 1 and tap.down and not shift_on then
      shift_on = true; hl.exec_cmd("omarchy-shell -q rob.hotkeys shiftStart")
    elseif state == 0 and shift_on then
      shift_on = false; hl.exec_cmd("omarchy-shell -q rob.hotkeys shiftEnd")
    end
  end
  if state == 1 and code ~= 125 and code ~= 126 then tap.clean = false; tap.waiting = false end
  if state == 1 and not MODS[code] then suppress() end
end

local last = { combo = nil, ms = -1e9 }   -- last recorded chord, for prefix sequences
local seen = {}            -- dedupe: the event can arrive once per keyboard device
local last_write = { combo = nil, ms = -1e9 }
local DUPLICATE_MS = 150   -- some keys arrive once per input device, a few ms apart

local function write(combo, ms)
  if combo == last_write.combo and ms - last_write.ms < DUPLICATE_MS then return end
  last_write.combo, last_write.ms = combo, ms
  if not counting() then return end
  local w = hl.get_active_window()
  local out = io.open(LOG, "a")
  if not out then return end
  out:write(os.time(), "\t", (w and w.class) or "", "\t", combo, "\n")
  out:close()
end

local function on_key(code, ms, state)
  local id = code .. ":" .. ms .. ":" .. state
  if seen[id] then return end
  seen = { [id] = true }
  super_event(code, ms, state)

  if MODS[code] then
    held[code] = (state == 1) or nil
    return
  end
  if state ~= 1 then return end
  local name = LAYOUT[code] or KEYS[code]
  if not name then return end

  local mods = {}
  for _, m in ipairs(MOD_ORDER) do
    for c, n in pairs(MODS) do
      if n == m and held[c] then table.insert(mods, m); break end
    end
  end
  if mods[1] == "SUPER" then
    if BY_POSITION[code] then name = KEYS[code]
    elseif POSITION_NAME[name] then return end   -- e.g. the German minus key, which is not Omarchy's "minus"
  end
  table.insert(mods, name)
  local chord = table.concat(mods, " + ")

  -- Second step of a prefix sequence ("CTRL + SPACE then X").
  if last.combo and ms - last.ms <= SEQUENCE_WINDOW_MS then
    local seq = last.combo .. " then " .. chord
    if known[seq] then
      write(seq, ms)
      last.combo = nil
      return
    end
  end

  if known[chord] and (#mods > 1 or (not LAYOUT[code] and special(name))) then
    write(chord, ms)
    last.combo, last.ms = chord, ms
  else
    last.combo = nil
  end
end
hl.on("input.keyboard.key", function(code, ms, state)
  -- Hyprland reports xkb keycodes (evdev + 8: Super_L is 133, Shift_L 50); every table here uses evdev codes.
  local ok, err = pcall(on_key, code - 8, ms, state)
  if not ok then
    local f = io.open(HOME .. "/.local/state/rob-hotkeys/lua-errors.log", "a")
    if f then f:write(os.date("%F %T "), "key hook: ", tostring(err), "\n"); f:close() end
  end
end)
