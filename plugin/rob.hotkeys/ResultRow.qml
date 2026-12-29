import QtQuick
import qs.Commons
import qs.Commons as Commons

// One hotkey: key caps, what it does, which app; red with the reason when the key clashes.
Rectangle {
  id: root
  property var entry: ({})
  property string appName: ""
  property bool highlighted: false
  property int uses: 0
  readonly property bool isMenu: !!entry.menu_id
  readonly property bool runnable: isMenu || entry.app === "omarchy"
  signal clicked()

  MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.clicked() }
  property real fontScale: 1.6
  readonly property bool clashes: !!(entry.collisions && entry.collisions.length)
  readonly property color red: "#ff5555"
  readonly property color textColor: clashes ? red : Commons.Color.popups.text

  implicitHeight: content.implicitHeight + Style.space(10)
  radius: Style.space(6)
  color: highlighted ? Qt.alpha(Commons.Color.popups.text, 0.08) : "transparent"
  border.width: clashes ? 1 : 0
  border.color: red

  Column {
    id: content
    anchors.left: parent.left; anchors.right: parent.right
    anchors.leftMargin: Style.space(8); anchors.rightMargin: Style.space(8)
    anchors.verticalCenter: parent.verticalCenter
    spacing: Style.space(3)

    Row {
      spacing: Style.space(8)
      KeyCaps { combo: root.entry.combo || ""; fontScale: root.fontScale; textColor: root.textColor }
      Text {
        visible: root.isMenu || (root.runnable && root.highlighted)
        anchors.verticalCenter: parent.verticalCenter
        textFormat: Text.PlainText
        text: !root.isMenu ? "Enter runs it" : root.highlighted ? "then pick it, or press Enter to open it now" : "then pick it in the menu"
        color: Qt.alpha(root.textColor, 0.7)
        font.family: Style.font.family
        font.pixelSize: Math.round(Style.font.bodySmall * root.fontScale)
      }
    }

    Text {
      width: parent.width
      wrapMode: Text.Wrap
      textFormat: Text.PlainText
      text: (root.appName !== "" ? root.appName + " · " : "") + (root.entry.action || "")
            + (root.uses > 0 ? "   ×" + root.uses : "")
      color: root.textColor
      font.family: Style.font.family
      font.pixelSize: Math.round(Style.font.body * root.fontScale)
    }

    Text {
      visible: root.clashes
      width: parent.width
      wrapMode: Text.Wrap
      textFormat: Text.PlainText
      text: root.clashes ? "⚠ " + root.entry.collisions[0].reason : ""
      color: root.red
      font.family: Style.font.family
      font.pixelSize: Math.round(Style.font.bodySmall * root.fontScale)
    }
  }
}
