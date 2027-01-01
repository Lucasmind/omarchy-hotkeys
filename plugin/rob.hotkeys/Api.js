.pragma library
// Small helpers shared by the search panel and the overlay. The daemon (hotkeys/daemon.py) does the work.

var BASE = "http://127.0.0.1:18111"

// GET a JSON endpoint; calls done(obj) or done(null). Returns the request so the caller can abort() it.
function get(path, done, timeoutMs) {
  var xhr = new XMLHttpRequest()
  var finished = false
  xhr.onreadystatechange = function() {
    if (xhr.readyState !== XMLHttpRequest.DONE || finished) return
    finished = true
    if (xhr.status !== 200) { done(null); return }
    try { done(JSON.parse(xhr.responseText)) } catch (e) { done(null) }
  }
  xhr.open("GET", BASE + path)
  if (timeoutMs) xhr.timeout = timeoutMs
  xhr.send()
  return xhr
}

function post(path) {
  var xhr = new XMLHttpRequest()
  xhr.open("POST", BASE + path)
  xhr.send()
}

function query(params) {
  var parts = []
  for (var k in params) if (params[k] !== undefined && params[k] !== "") parts.push(k + "=" + encodeURIComponent(params[k]))
  return parts.length ? "?" + parts.join("&") : ""
}

var NAMES = { "SUPER": "Super", "CTRL": "Ctrl", "ALT": "Alt", "SHIFT": "Shift", "RETURN": "Enter", "ESCAPE": "Esc",
  "SPACE": "Space", "TAB": "Tab", "BACKSPACE": "Backspace", "DELETE": "Del", "PAGE_UP": "PgUp", "PAGE_DOWN": "PgDn",
  "COMMA": ",", "PERIOD": ".", "SLASH": "/", "SEMICOLON": ";", "APOSTROPHE": "'", "BRACKETLEFT": "[", "BRACKETRIGHT": "]",
  "MINUS": "-", "EQUAL": "=", "GRAVE": "`", "BACKSLASH": "\\", "PLUS": "+", "MOUSE:272": "Left click", "MOUSE:273": "Right click",
  "LEFT": "←", "RIGHT": "→", "UP": "↑", "DOWN": "↓", "PRINT": "Print", "ALT_R": "Right Alt", "ARROW_LEFT": "←", "ARROW_RIGHT": "→", "ARROW_UP": "↑", "ARROW_DOWN": "↓", "HOME": "Home", "END": "End", "SUPER_L": "Super" }

var XF86 = { "AUDIORAISEVOLUME": "Volume up key", "AUDIOLOWERVOLUME": "Volume down key", "AUDIOMUTE": "Mute key",
  "AUDIOMICMUTE": "Mic mute key", "AUDIOPLAY": "Play key", "AUDIOPAUSE": "Pause key", "AUDIONEXT": "Next track key",
  "AUDIOPREV": "Previous track key", "AUDIOSTOP": "Stop key", "MONBRIGHTNESSUP": "Brightness up key",
  "MONBRIGHTNESSDOWN": "Brightness down key", "KBDBRIGHTNESSUP": "Keyboard light up key",
  "KBDBRIGHTNESSDOWN": "Keyboard light down key", "KBDLIGHTONOFF": "Keyboard light key", "POWEROFF": "Power key",
  "CALCULATOR": "Calculator key", "TOUCHPADTOGGLE": "Touchpad key", "TOUCHPADOFF": "Touchpad off key",
  "TOUCHPADON": "Touchpad on key" }

function keyName(k) {
  if (NAMES[k] !== undefined) return NAMES[k]
  if (k.indexOf("XF86") === 0) return XF86[k.substring(4)] || "Media key"
  if (/^MOUSE_(UP|DOWN)$/.test(k)) return "Wheel " + (k === "MOUSE_UP" ? "up" : "down")
  if (k.length === 1) return k
  return k.charAt(0) + k.substring(1).toLowerCase()
}

// "CTRL + SPACE then SHIFT + P" -> [["Ctrl","Space"],["Shift","P"]]
function caps(combo) {
  return String(combo).split(" then ").map(function(chord) {
    return chord.split(" + ").map(keyName)
  })
}

// Fold rows that differ only by one trailing number ("Switch to workspace 1".."10") into one row with a key range.
// Groups of fewer than 3 stay as separate rows. Entries with collisions are never folded.
function groupKey(e) {
  var m = /^(.*?)(\d+)$/.exec(e.combo), a = /^(.*?)(\d+)(.*)$/.exec(e.action)
  if (!m || !a) return null
  var clash = e.collisions && e.collisions.length ? e.collisions[0].reason.replace(/\d+/g, "#") : ""
  return { key: e.app + "|" + m[1] + "|" + a[1] + "#" + a[3] + "|" + clash, num: m[2], comboHead: m[1], actionHead: a[1],
           actionTail: a[3], clash: clash }
}

function collapse(entries) {
  var counts = {}
  for (var i = 0; i < entries.length; i++) {
    var g = groupKey(entries[i]); if (g) counts[g.key] = (counts[g.key] || []).concat([g.num])
  }
  var out = [], done = {}
  for (var j = 0; j < entries.length; j++) {
    var e = entries[j], k = groupKey(e)
    if (!k || counts[k.key].length < 3) { out.push(e); continue }
    if (done[k.key]) continue
    done[k.key] = true
    var nums = counts[k.key], first = nums[0], last = nums[nums.length - 1]
    var reason = k.clash ? [{ id: e.collisions[0].id, reason: k.clash.replace("#", first + "–" + last).replace(/#/g, "") }] : []
    out.push({ id: e.id, app: e.app, category: e.category, collisions: reason, source: e.source,
               combo: k.comboHead + first + "…" + last,
               action: (k.actionHead + first + "–" + last + k.actionTail).trim() })
  }
  return out
}
