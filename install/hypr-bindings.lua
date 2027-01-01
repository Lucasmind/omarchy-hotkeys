-- rob.hotkeys: hold Super for the cheat sheet; add Shift to narrow it to Super+Shift keys; double-tap Super for search.
-- rob_hotkeys_call never lets an error escape into Hyprland: it falls back to the plain show/hide and logs the error.
function rob_hotkeys_call(name)
  local ok, err = pcall(function() rob_hotkeys[name]() end)
  if ok then return end
  hl.exec_cmd("omarchy-shell -q rob.hotkeys " .. (name == "super_press" and "holdStart" or "holdEnd"))
  local f = io.open(os.getenv("HOME") .. "/.local/state/rob-hotkeys/lua-errors.log", "a")
  if f then f:write(os.date("%F %T "), name, ": ", tostring(err), "\n"); f:close() end
end
-- Non-consuming, so every other Super shortcut keeps working.
o.bind_hold("Super_L", "Hotkeys cheat sheet (hold Super)", function() rob_hotkeys_call("super_press") end,
  "Hotkeys cheat sheet: hide", function() rob_hotkeys_call("super_release") end, { non_consuming = true })
-- Shift, double tap, hiding the sheet and the usage counter.
pcall(dofile, os.getenv("HOME") .. "/.config/hypr/hotkeys-usage.lua")
