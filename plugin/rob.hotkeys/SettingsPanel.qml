import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Api.js" as Api

// Right-click on the bar icon: how the cheat sheet behaves, the usage counter, and which model the search uses.
Panel {
  id: root
  moduleName: "rob.hotkeys"
  ipcTarget: "rob.hotkeys.settings"
  manageIpc: false

  property var anchorItem: null
  property var prefs: null
  property int holdDelayMs: 700     // in effect now, wherever it was set
  property var usage: null          // /usage
  property var model: null          // /model: {using, off, locked}
  property var choices: null        // /models, once asked for
  property bool finding: false

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  readonly property color ink: Commons.Color.popups.text
  readonly property color dim: Qt.alpha(ink, 0.6)

  function open() { root.choices = null; root.refresh(); root.controller.show() }
  function close() { root.controller.hide() }
  function refresh() {
    Api.get("/usage", function(u) { root.usage = u }, 1500)
    Api.get("/model", function(m) { root.model = m }, 1500)
  }
  // Asks every model server on this machine, which can wake one that sleeps, so only when asked to.
  function findModels() {
    root.finding = true
    Api.get("/models", function(r) { root.finding = false; root.choices = r ? r.models : []
      if (root.opened && root.choices.length) modelPick.open()   // show where they went
    }, 60000)
  }
  function modelOptions() {
    var out = [{ value: "", label: strings.t("settings.model.auto") }, { value: "off", label: strings.t("settings.model.off") }]
    var list = root.choices || [], picked = root.modelValue(), seen = false
    for (var i = 0; i < list.length; i++) {
      var value = JSON.stringify({ url: list[i].url, name: list[i].model })
      if (value === picked) seen = true
      out.push({ value: value, label: list[i].model + " · " + list[i].server + (list[i].small ? " · " + strings.t("settings.model.small") : "") })
    }
    if (!seen && picked !== "" && picked !== "off") out.push({ value: picked, label: root.prefs.model.name })
    return out
  }
  function modelValue() {
    var m = root.prefs ? root.prefs.model : ""
    return m && typeof m === "object" ? JSON.stringify({ url: m.url, name: m.name }) : String(m)
  }
  function foundText() {
    var n = root.choices ? root.choices.length : 0
    if (!n) return strings.t("settings.model.nothing")
    var text = (n === 1 ? strings.t("settings.model.found.one") : strings.t("settings.model.found").replace("%1", n))
    return root.choices.some(function(m) { return m.small === true }) ? text + " " + strings.t("settings.model.about") : text
  }
  function modelText() {
    if (!root.model) return strings.t("daemon.down")
    if (root.model.off) return strings.t("settings.model.isoff")
    if (!root.model.using) return strings.t("settings.model.none")
    return strings.t("settings.model.using").replace("%1", root.model.using.model).replace("%2", root.model.using.server)
  }

  component Note: Text {
    width: parent ? parent.width : 0
    wrapMode: Text.WordWrap
    textFormat: Text.PlainText
    color: root.dim
    font.family: Style.font.family
    font.pixelSize: Style.font.caption
  }

  Timer { id: later; interval: 300; onTriggered: root.refresh() }

  KeyboardPanel {
    id: panel
    anchorItem: root.anchorItem
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: keys
    contentWidth: panel.fittedContentWidth(Style.space(380))
    contentHeight: panel.fittedContentHeight(column.implicitHeight, Style.space(760))

    PanelKeyCatcher {
      id: keys
      anchors.fill: parent
      blocked: modelPick.popupOpen
      onCloseRequested: root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }

      Column {
        id: column
        width: parent.width
        spacing: Style.space(12)
        readonly property bool on: root.prefs ? root.prefs.enabled : true

        PanelHero {
          width: parent.width
          title: strings.t("settings.title")
          meta: column.on ? strings.t("settings.on") : strings.t("settings.off")
          foreground: root.ink
          fontFamily: Style.font.family
          iconOpacity: column.on ? 1 : 0.5
          iconComponent: Component {
            Text { text: "\u{F030C}"; color: root.ink; font.family: Style.font.family; font.pixelSize: Style.font.display }
          }
          trailingControl: Component {
            ToggleSwitch {
              checked: column.on
              foreground: root.ink
              onToggled: root.prefs.set("enabled", !column.on)
            }
          }
        }

        PanelSeparator { foreground: root.ink }
        PanelSectionHeader { text: strings.t("settings.hold"); foreground: root.ink; fontFamily: Style.font.family }

        ButtonGroup {
          options: [
            { value: "300", label: strings.t("settings.quick") },
            { value: "700", label: strings.t("settings.normal") },
            { value: "1000", label: strings.t("settings.relaxed") }
          ]
          value: String(root.holdDelayMs)
          enabled: column.on
          foreground: root.ink
          fontFamily: Style.font.family
          onChanged: function(v) { root.prefs.set("holdDelayMs", Number(v)) }
        }
        Note { text: strings.t("settings.hides") }

        Toggle {
          width: parent.width
          label: strings.t("settings.fullscreen")
          description: strings.t("settings.fullscreen.about")
          checked: root.prefs ? root.prefs.overFullscreen : false
          enabled: column.on
          foreground: root.ink
          onClicked: root.prefs.set("overFullscreen", !root.prefs.overFullscreen)
        }

        PanelSeparator { foreground: root.ink }
        PanelSectionHeader { text: strings.t("settings.usage"); foreground: root.ink; fontFamily: Style.font.family }

        Toggle {
          width: parent.width
          label: strings.t("settings.count")
          description: strings.t("settings.count.about")
          checked: root.prefs ? root.prefs.learning : true
          foreground: root.ink
          onClicked: root.prefs.set("learning", !root.prefs.learning)
        }
        Item {
          width: parent.width
          height: reset.implicitHeight
          visible: root.usage !== null
          Note {
            width: parent.width - reset.width - Style.space(10)
            anchors.verticalCenter: parent.verticalCenter
            text: strings.t("settings.counted").replace("%1", root.usage ? root.usage.total : 0)
          }
          Button {
            id: reset
            anchors.right: parent.right
            text: strings.t("settings.reset")
            bordered: true
            foreground: root.ink
            onClicked: { Api.post("/usage/reset"); later.restart() }
          }
        }

        PanelSeparator { foreground: root.ink }
        PanelSectionHeader { text: strings.t("settings.model"); foreground: root.ink; fontFamily: Style.font.family }

        Note { text: root.modelText() }
        Note { visible: root.model !== null && root.model.locked === true; text: strings.t("settings.model.locked") }
        Dropdown {
          id: modelPick
          width: parent.width
          visible: root.model !== null && !root.model.locked
          showLabel: false
          options: root.modelOptions()
          value: root.modelValue()
          onChanged: function(v) { root.prefs.set("model", v.charAt(0) === "{" ? JSON.parse(v) : v); later.restart() }
        }
        Button {
          visible: modelPick.visible && root.choices === null
          enabled: !root.finding
          text: root.finding ? strings.t("settings.model.finding") : strings.t("settings.model.find")
          bordered: true
          foreground: root.ink
          onClicked: root.findModels()
        }
        Note {
          visible: modelPick.visible && root.choices !== null
          text: root.foundText()
        }
      }
    }
  }
}
