import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Api.js" as Api

// The plain-words hotkey search under the bar icon. Every keystroke shows word matches at once (/words, no model);
// a short pause sends the unfinished question to the model (/search), whose ranking replaces them about 0.3 s later.
// Only the latest text counts: an older request is aborted, and an answer for older text is dropped.
Panel {
  id: root
  moduleName: "rob.hotkeys"
  ipcTarget: "rob.hotkeys.search"
  manageIpc: false

  property var anchorItem: null
  property var hostWidget: null
  property var prefs: null

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  // id -> entry, and app id -> display name, from the daemon's /keymap.
  property var byId: ({})
  property var appNames: ({})
  property var contextApps: []
  property var usage: ({})          // "<entry id>" -> times used      // app ids open on the current workspace (boosts the ranking)
  property var results: []          // entries shown, best first
  property string source: ""        // "qwen" | "words"
  property string note: ""
  property bool daemonDown: false
  property int selected: 0
  property var wordsReq: null
  property var searchReq: null
  readonly property real fontScale: Number(root.settings && root.settings.fontScale) || 1.6

  function open() {
    loadKeymap()
    Api.get("/context?wake=1", function(ctx) {
      if (!ctx) return
      root.contextApps = ctx.apps.map(function(a) { return a.app }).filter(function(a) { return a !== "omarchy" })
    }, 1500)
    Api.get("/usage", function(u) { if (u) root.usage = u.counts }, 1500)
    root.controller.show()
  }
  function close() {
    if (root.searchReq) root.searchReq.abort()
    root.controller.hide()
  }
  // Enter (or a click) on a result runs it:
  // - a menu item through Omarchy's own menu (`omarchy menu summon <id>` runs an action row, opens a submenu row);
  // - an Omarchy (Hyprland) shortcut through hotkeys-bindrecord.lua, which kept what each bind does. It runs a moment
  //   after the panel closes, so it acts on the window that was focused before.
  // App shortcuts (Chrome, tmux, ...) can't be run from here; the panel just closes.
  function activate(index) {
    var e = root.results[index]
    root.close()
    if (!e || !root.bar || typeof root.bar.run !== "function") return
    if (e.menu_id) {
      if (/^[a-z0-9][a-z0-9._-]*$/.test(e.menu_id)) root.bar.run("omarchy menu summon " + e.menu_id)
    } else if (e.app === "omarchy" && /^[A-Za-z0-9_ +:]+$/.test(e.combo || "")) {
      root.bar.run("sleep 0.2; hyprctl repl 'return rob_hotkeys.trigger(\"" + e.combo + "\")'")
    }
  }

  function toggle() { if (root.opened) root.close(); else root.open() }

  function loadKeymap() {
    Api.get("/keymap", function(km) {
      root.daemonDown = km === null
      if (!km) return
      var m = {}
      for (var i = 0; i < km.entries.length; i++) m[km.entries[i].id] = km.entries[i]
      var names = {}
      for (var k in km.apps) names[k] = km.apps[k].name
      root.byId = m; root.appNames = names
    }, 3000)
  }

  function show(ids, src, note) {
    var list = []
    for (var i = 0; i < ids.length; i++) if (root.byId[ids[i]]) list.push(root.byId[ids[i]])
    // While a question is still being typed, an empty answer ("how do i ") keeps the last useful list.
    if (list.length === 0 && root.results.length > 0) { root.source = src; return }
    root.results = list; root.source = src; root.note = note || ""; root.selected = 0
  }

  function onQuery(text) {
    if (root.wordsReq) root.wordsReq.abort()
    if (root.searchReq) root.searchReq.abort()
    debounce.stop()
    if (text.trim() === "") { root.results = []; root.source = ""; root.note = ""; return }
    var apps = root.contextApps.join(",")
    root.source = "pending"
    root.wordsReq = Api.get("/words" + Api.query({ q: text, apps: apps }), function(r) {
      root.daemonDown = r === null
      // Keep a model answer for this same text if it already arrived.
      if (r && filter.text === text && root.source !== "qwen") root.show(r.ids, "words", "")
    }, 1000)
    debounce.restart()
  }

  Timer {
    id: debounce
    interval: 100
    onTriggered: {
      var text = filter.text
      root.ask(text, 0)
    }
  }

  // Ask the model. The first try waits 0.6 s. If it is busy or still loading, show the word matches and ask
  // again with a long wait: the question queues behind the subagent's current step and the answer replaces the list.
  function ask(text, attempt) {
    var params = { q: text, apps: root.contextApps.join(",") }
    if (attempt > 0) params.deadline = 20
    root.searchReq = Api.get("/search" + Api.query(params), function(r) {
      if (!r || r.stale || filter.text !== text) return
      if (r.source === "qwen") { root.show(r.ids, "qwen", ""); return }
      if (r.note === "model busy" && attempt === 0) {
        root.show(r.ids, "words", strings.t("note.waiting"))
        root.ask(text, 1)
        return
      }
      if (root.prefs && root.prefs.model === "off") { root.show(r.ids, "words", ""); return }
      root.show(r.ids, "words", r.note === "model busy" ? strings.t("note.busy")
                                : r.note === "model offline" ? strings.t("note.offline") : strings.t("note.nomatch"))
    }, attempt > 0 ? 25000 : 4000)
  }



  KeyboardPanel {
    id: panel
    anchorItem: root.anchorItem
    owner: root.hostWidget || root
    bar: root.bar
    open: root.opened
    centerOnBar: false
    focusTarget: filter
    contentWidth: panel.fittedContentWidth(Style.space(Math.round(560 * Math.min(root.fontScale, 1.4))))
    contentHeight: panel.fittedContentHeight(column.implicitHeight)

    Item {
      id: keys
      anchors.fill: parent
      Keys.onPressed: function(event) {
        if (event.key === Qt.Key_Escape) { root.close(); event.accepted = true }
        else if (event.key === Qt.Key_Down) { root.selected = Math.min(root.selected + 1, root.results.length - 1); event.accepted = true }
        else if (event.key === Qt.Key_Up) { root.selected = Math.max(root.selected - 1, 0); event.accepted = true }
        else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) { root.activate(root.selected); event.accepted = true }
      }

      Column {
        id: column
        width: parent.width
        spacing: Style.space(10)

        FilterInput {
          id: filter
          width: parent.width
          keyHandler: keys
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Math.round(Style.font.title * root.fontScale)
          onTextChanged: root.onQuery(text)
          onVisibleChanged: if (!visible) text = ""

          Text {
            anchors.fill: parent
            visible: filter.text === ""
            textFormat: Text.PlainText
            text: strings.t("placeholder")
            color: Qt.alpha(Commons.Color.popups.text, 0.45)
            font: filter.font
          }
        }

        Rectangle { width: parent.width; height: 1; color: Qt.alpha(Commons.Color.popups.text, 0.15) }

        Text {
          visible: root.daemonDown || (filter.text !== "" && root.results.length === 0)
          textFormat: Text.PlainText
          text: root.daemonDown ? strings.t("daemon.down") : strings.t("nothing")
          color: Qt.alpha(Commons.Color.popups.text, 0.6)
          font.family: Style.font.family
          font.pixelSize: Math.round(Style.font.body * root.fontScale)
        }

        Repeater {
          model: root.results
          delegate: ResultRow {
            required property var modelData
            required property int index
            width: column.width
            entry: modelData
            appName: modelData.app === "omarchy" ? "" : (root.appNames[modelData.app] || modelData.app)
            highlighted: index === root.selected
            uses: Number(root.usage[String(modelData.id)] || 0)
            onClicked: root.activate(index)
            fontScale: root.fontScale
          }
        }

        Text {
          visible: root.results.length > 0
          textFormat: Text.PlainText
          text: (root.source === "qwen" ? strings.t("source.qwen") : strings.t("source.words"))
                + (root.note !== "" ? " · " + root.note : "")
          color: root.note !== "" ? Commons.Color.accent : Qt.alpha(Commons.Color.popups.text, 0.45)
          font.family: Style.font.family
          font.pixelSize: Math.round(Style.font.bodySmall * Math.min(root.fontScale, 1.4))
        }
      }
    }
  }
}
