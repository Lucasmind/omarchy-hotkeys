-- rob.hotkeys: remember what each key bind does, so the hotkey search can run a shortcut when Enter is pressed on it.
-- Record-only: every hl.bind / hl.unbind call goes through to Hyprland unchanged, with the same arguments and result.
rob_hotkeys = rob_hotkeys or {}
local actions = {}
local function norm(keys)
  if type(keys) ~= "string" then return nil end
  local parts = {}
  for p in keys:gmatch("[^+]+") do parts[#parts + 1] = p:gsub("%s", ""):upper() end
  if #parts == 0 then return nil end
  local key = table.remove(parts)
  table.sort(parts)
  parts[#parts + 1] = key
  return table.concat(parts, "+")
end
local real_bind, real_unbind = hl.bind, hl.unbind
hl.bind = function(keys, dispatcher, opts, ...)
  pcall(function()
    local k = norm(keys)
    if k and not (opts and (opts.release or opts.mouse)) then actions[k] = dispatcher end
  end)
  return real_bind(keys, dispatcher, opts, ...)
end
hl.unbind = function(keys, ...)
  pcall(function() local k = norm(keys); if k then actions[k] = nil end end)
  return real_unbind(keys, ...)
end
-- Omarchy binds some keys by evdev keycode; the keymap shows them by name.
local KEYCODES = { MINUS = 20, EQUAL = 21, BRACKETLEFT = 34, BRACKETRIGHT = 35, GRAVE = 49, F23 = 201 }
-- Number keys are bound by keycode (code:10 is 1 ... code:19 is 0); the keymap shows them as digits.
local function find(combo)
  local k = norm(combo) or ""
  if actions[k] ~= nil then return actions[k] end
  local head, last = k:match("^(.-)([^+]+)$")
  if not last then return nil end
  local code = KEYCODES[last]
  if not code and last:match("^%d$") then code = (last == "0") and 19 or 9 + tonumber(last) end
  if code then return actions[head .. "CODE:" .. code] end
end
function rob_hotkeys.has(combo) return find(combo) ~= nil end
-- hyprctl repl 'return rob_hotkeys.trigger("SUPER + ESCAPE")'
function rob_hotkeys.trigger(combo)
  local d = find(combo)
  if d == nil then return "unknown" end
  if type(d) == "function" then d() else hl.dispatch(d) end
  return "ok"
end
