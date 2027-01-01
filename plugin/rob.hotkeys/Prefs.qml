import QtQuick
import Quickshell
import Quickshell.Io

// The settings panel's choices, in ~/.config/rob-hotkeys/settings.json. Only this file writes them;
// the daemon reads "model" and hotkeys-usage.lua reads "learning".
Item {
  id: root
  property var values: ({})
  readonly property bool enabled: values.enabled !== false
  readonly property bool overFullscreen: values.overFullscreen === true
  readonly property bool learning: values.learning !== false
  readonly property int holdDelayMs: Number(values.holdDelayMs) || 0   // 0: not chosen here
  readonly property var model: values.model || ""                      // "" automatic, "off", or {url, name}

  function set(key, value) {
    var next = JSON.parse(JSON.stringify(root.values))
    next[key] = value
    root.values = next
    file.setText(JSON.stringify(next, null, 2) + "\n")
  }

  FileView {
    id: file
    path: Quickshell.env("HOME") + "/.config/rob-hotkeys/settings.json"
    atomicWrites: true
    blockWrites: true
    printErrors: false
    watchChanges: true
    onFileChanged: reload()
    onLoaded: {
      try {
        var saved = JSON.parse(text())
        if (saved && typeof saved === "object" && !Array.isArray(saved)) root.values = saved
      } catch (e) { console.warn("rob.hotkeys: settings.json is not valid JSON, using the defaults") }
    }
  }
}
