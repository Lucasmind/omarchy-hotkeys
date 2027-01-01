import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Hotkeys: a keyboard icon in the bar. Left click opens the plain-words search (SearchPanel.qml) under it,
// right click the settings (SettingsPanel.qml).
// The Super-hold cheat sheet (Overlay.qml) lives here too, so it is always loaded while the widget is on the bar.
// Hyprland drives the overlay over IPC:
//   omarchy-shell -q rob.hotkeys holdStart | holdEnd | holdCancel | shiftStart | shiftEnd | doubleTap
BarWidget {
  id: root
  moduleName: "rob.hotkeys"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  // Shape contract for shell.summon/hide/toggle routing (the bar looks for open/close/opened on the widget root).
  readonly property bool opened: panelLoader.item ? panelLoader.item.opened === true : false
  function open() { settingsPanel.close(); if (panelLoader.item) panelLoader.item.open() }
  function close() { if (panelLoader.item) panelLoader.item.close() }
  function togglePanel() { if (root.opened) root.close(); else root.open() }
  function toggleSettings() { if (settingsPanel.opened) settingsPanel.close(); else { root.close(); settingsPanel.open() } }
  readonly property bool popoutSwitchClosing: panelLoader.item ? panelLoader.item.popoutSwitchClosing === true : false
  function closeForPopoutSwitch() { if (panelLoader.item) panelLoader.item.closeForPopoutSwitch() }

  function injectPanel() {
    var target = panelLoader.item
    if (!target) return
    if ("bar" in target) target.bar = root.bar
    if ("settings" in target) target.settings = root.settings
    if ("anchorItem" in target) target.anchorItem = button
    if ("hostWidget" in target) target.hostWidget = root
    if ("prefs" in target) target.prefs = prefs
  }
  onBarChanged: injectPanel()
  onSettingsChanged: injectPanel()

  Prefs { id: prefs }

  SettingsPanel {
    id: settingsPanel
    bar: root.bar
    anchorItem: button
    prefs: prefs
    holdDelayMs: overlay.holdDelayMs
  }

  Loader {
    id: panelLoader
    active: true
    source: Qt.resolvedUrl("SearchPanel.qml")
    visible: false
    onLoaded: { root.injectPanel(); Qt.callLater(root.injectPanel) }
  }

  Overlay {
    id: overlay
    fontScale: Number(root.settings && root.settings.fontScale) || 1.6
    holdDelayMs: prefs.holdDelayMs || Number(root.settings && root.settings.holdDelayMs) || 700
    enabled: prefs.enabled
    overFullscreen: prefs.overFullscreen
  }

  ShellIpc {
    target: "rob.hotkeys"
    function open(): void { root.open() }
    function close(): void { root.close() }
    function toggle(): void { root.togglePanel() }
    function holdStart(): void { overlay.holdStart() }
    function holdEnd(): void { overlay.holdEnd() }
    function holdCancel(): void { overlay.holdCancel() }
    function doubleTap(): void { if (prefs.enabled) root.open() }
    function settings(): void { root.toggleSettings() }
    function shiftStart(): void { overlay.shiftStart() }
    function shiftEnd(): void { overlay.shiftEnd() }
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "\u{F030C}"
    opacity: prefs.enabled ? 1 : 0.45
    tooltipText: prefs.enabled ? strings.t("tooltip") : strings.t("tooltip.off")
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) root.toggleSettings()
      else root.togglePanel()
    }
  }
}
