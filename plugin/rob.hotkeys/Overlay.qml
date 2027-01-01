import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Api.js" as Api

// The Super-hold cheat sheet. Hyprland calls holdStart on Super press and holdEnd on release
// (o.bind_hold in bindings.lua); it shows after holdDelayMs so quick Super combos never flash it.
// It never takes the keyboard (Super chords must still reach Hyprland) and lets clicks through.
// Shown: Omarchy's Super keys plus the keys of the apps open on the current workspace; Super+Shift held
// narrows it to Super+Shift keys, drawn larger. Keys that clash are red.
Item {
  id: root
  property real fontScale: 1.6
  property int holdDelayMs: 1000
  property bool enabled: true
  property bool overFullscreen: false
  property bool held: false
  property bool ready: false       // held for holdDelayMs
  property bool cancelled: false   // a shortcut was pressed: stay hidden until Super is let go
  property double cancelledAt: 0
  // Games never get the sheet; other full-screen windows only if the person wants it.
  readonly property bool blocked: !ctx || ctx.game === true || (ctx.fullscreen === true && !overFullscreen)
  readonly property bool shown: enabled && held && ready && !cancelled && !blocked
  property bool shiftFilter: false
  property var ctx: null           // /context: {workspace, apps:[{app,name}], entries:[...]}
  property var items: []
  property var usage: ({})        // "<entry id>" -> times used (from /usage)
  // Empty workspace: how to launch the common apps, most used first (this order until there are counts).
  readonly property var launchers: ["Terminal", "Browser", "File manager", "Editor", "Herdr", "Tmux", "Obsidian",
    "Passwords", "Music", "Email", "Calculator", "Signal", "YouTube", "WhatsApp", "ChatGPT", "Omawrite", "Google Photos",
    "Google Maps", "Google Messages", "Grok", "X", "Music TUI"]
  readonly property int maxLaunchers: 6
  readonly property int maxMostUsed: 6

  function uses(id) { return Number(root.usage[String(id)] || 0) }
  readonly property real effectiveScale: shiftFilter ? fontScale * 1.35 : fontScale
  readonly property color red: "#ff5555"

  function holdStart() {
    if (!root.enabled) return
    // Each call is its own process, so on a very quick shortcut the cancel can arrive first.
    root.cancelled = Date.now() - root.cancelledAt < 80
    root.held = true
    root.ready = false
    root.ctx = null                // what was open last time may not be now
    Api.get("/context", function(c) { if (c) { root.ctx = c; root.rebuild() } }, 1500)
    Api.get("/usage", function(u) { if (u) { root.usage = u.counts; root.rebuild() } }, 1500)
    delay.restart()
  }
  function holdEnd() { root.held = false; delay.stop(); root.ready = false; root.shiftFilter = false }
  function holdCancel() { root.cancelled = true; root.cancelledAt = Date.now() }
  function shiftStart() { root.shiftFilter = true; root.rebuild() }
  function shiftEnd() { root.shiftFilter = false; root.rebuild() }

  Timer { id: delay; interval: root.holdDelayMs; onTriggered: root.ready = true }

  readonly property int maxAppRows: 10

  function mods(combo) { var p = combo.split(" + "); return p.slice(0, p.length - 1).join(" + ") }
  function lastKey(combo) { var p = combo.split(" + "); return p[p.length - 1] }

  // items: a flat list of {kind: "header", title} and {kind: "row", combo, action, clash} that the Flow below
  // pours top to bottom, column after column.
  function rebuild() {
    if (!root.ctx) { root.items = []; return }
    var layer = root.shiftFilter ? "SUPER + SHIFT" : "SUPER"
    var items = []
    var omarchy = root.ctx.entries.filter(function(e) {
      return e.app === "omarchy" && e.chords.length === 1 && root.mods(e.combo) === layer
             && e.combo !== "SUPER + SUPER_L"   // the sheet itself
    })
    // Most used first, so the keys you reach for are always in the same top-left spot.
    var used = omarchy.filter(function(e) { return root.uses(e.id) > 0 })
    used.sort(function(x, y) { return root.uses(y.id) - root.uses(x.id) || x.id - y.id })
    if (used.length) {
      items.push({ kind: "header", title: "Most used" })
      used.slice(0, root.maxMostUsed).forEach(function(e) {
        items.push({ kind: "row", combo: e.combo.substring(layer.length + 3), action: e.action, uses: root.uses(e.id),
                     clash: e.collisions.length ? e.collisions[0].reason : "" })
      })
    }
    var openApps = root.ctx.apps.filter(function(a) { return a.app !== "omarchy" })
    if (!root.shiftFilter && !openApps.length) {
      var seen = {}, launch = root.ctx.entries.filter(function(e) {
        return e.app === "omarchy" && e.chords.length === 1 && root.launchers.indexOf(e.action) >= 0
      })
      launch.sort(function(x, y) {
        return root.uses(y.id) - root.uses(x.id) || root.launchers.indexOf(x.action) - root.launchers.indexOf(y.action) || x.id - y.id
      })
      launch = launch.filter(function(e) { if (seen[e.action]) return false; seen[e.action] = true; return true })
      if (launch.length) {
        items.push({ kind: "header", title: "Launch apps" })
        launch.slice(0, root.maxLaunchers).forEach(function(e) {
          // Mixed layers here, so show the whole chord, with Super.
          items.push({ kind: "row", combo: e.combo, action: e.action, uses: root.uses(e.id),
                       clash: e.collisions.length ? e.collisions[0].reason : "" })
        })
      }
    }
    var byCat = {}, order = []
    Api.collapse(omarchy).forEach(function(e) {
      if (!byCat[e.category]) { byCat[e.category] = []; order.push(e.category) }
      byCat[e.category].push(e)
    })
    order.forEach(function(cat) {
      items.push({ kind: "header", title: cat })
      byCat[cat].forEach(function(e) {
        // Super (and Shift) are already held, so show only the key that finishes the chord.
        var key = e.combo.substring(layer.length + 3)
        items.push({ kind: "row", combo: key, action: e.action, uses: root.uses(e.id),
                     clash: e.collisions.length ? e.collisions[0].reason : "" })
      })
    })
    if (!root.shiftFilter) {
      root.ctx.apps.forEach(function(a) {
        if (a.app === "omarchy") return
        var rows = Api.collapse(root.ctx.entries.filter(function(e) { return e.app === a.app && e.action !== "Prefix key" }))
        rows.sort(function(x, y) { return (y.collisions.length > 0) - (x.collisions.length > 0) || root.uses(y.id) - root.uses(x.id) })
        if (!rows.length) return
        items.push({ kind: "header", title: a.name })
        rows.slice(0, root.maxAppRows).forEach(function(e) {
          items.push({ kind: "row", combo: e.combo, action: e.action, uses: root.uses(e.id),
                       clash: e.collisions.length ? e.collisions[0].reason : "" })
        })
      })
    }
    root.items = items
  }

  OverlayWindow {
    id: window
    shown: root.shown
    shownKeyboardFocus: WlrKeyboardFocus.None
    WlrLayershell.namespace: "rob-hotkeys"
    mask: Region {}
    color: "transparent"

    Rectangle {
      anchors.fill: parent
      color: Qt.alpha(Commons.Color.background, 0.94)
      opacity: root.shown ? 1 : 0
    }

    Item {
      id: stage
      anchors.fill: parent
      anchors.margins: Style.space(40)
      anchors.topMargin: Style.space(56)
      opacity: root.shown ? 1 : 0

      readonly property real s: root.effectiveScale
      readonly property real colWidth: Style.space(Math.round(300 * s))

      Text {
        id: title
        textFormat: Text.PlainText
        text: root.shiftFilter ? "Super + Shift + …" : "Super + …   (add Shift for more)"
        color: Commons.Color.accent
        font.family: Style.font.family
        font.bold: true
        font.pixelSize: Math.round(Style.font.title * stage.s)
      }

      Flow {
        id: flow
        anchors.top: title.bottom
        anchors.topMargin: Style.space(16)
        width: stage.width
        height: stage.height - title.height - Style.space(16)
        flow: Flow.TopToBottom
        spacing: Style.space(Math.round(4 * stage.s))
        // If the columns still run past the right edge, shrink a little, never below 70%.
        readonly property real fit: childrenRect.width > width ? Math.max(0.7, width / childrenRect.width) : 1
        transform: Scale { xScale: flow.fit; yScale: flow.fit }

        Repeater {
          model: root.items
          delegate: Item {
            required property var modelData
            width: stage.colWidth
            height: modelData.kind === "header" ? header.implicitHeight + Style.space(Math.round(8 * stage.s)) : row.implicitHeight

            Text {
              id: header
              visible: modelData.kind === "header"
              anchors.bottom: parent.bottom
              textFormat: Text.PlainText
              text: modelData.title || ""
              color: Commons.Color.accent
              font.family: Style.font.family
              font.bold: true
              font.pixelSize: Math.round(Style.font.subtitle * stage.s)
            }

            Row {
              id: row
              visible: modelData.kind === "row"
              spacing: Style.space(Math.round(8 * stage.s))
              readonly property color ink: modelData.clash ? root.red : Commons.Color.foreground
              KeyCaps {
                anchors.verticalCenter: parent.verticalCenter
                combo: modelData.combo || ""
                fontScale: stage.s * 0.8
                textColor: row.ink
              }
              Text {
                anchors.verticalCenter: parent.verticalCenter
                width: stage.colWidth - x - Style.space(12)
                elide: Text.ElideRight
                textFormat: Text.PlainText
                text: (modelData.action || "") + (modelData.uses ? "  ×" + modelData.uses : "")
                      + (modelData.clash ? "  ⚠ " + modelData.clash : "")
                color: modelData.clash ? root.red : Qt.alpha(Commons.Color.foreground, 0.9)
                font.family: Style.font.family
                font.pixelSize: Math.round(Style.font.body * stage.s)
              }
            }
          }
        }
      }
    }
  }
}
