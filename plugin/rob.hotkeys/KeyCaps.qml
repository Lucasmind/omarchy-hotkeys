import QtQuick
import qs.Commons
import qs.Commons as Commons
import "Api.js" as Api

// A key combination drawn as key caps: [Super] [Shift] [3], with "then" between the chords of a sequence.
Row {
  id: root
  property string combo: ""
  property real fontScale: 1.6
  property color textColor: Commons.Color.popups.text
  spacing: Style.space(4)

  Repeater {
    model: Api.caps(root.combo)
    delegate: Row {
      required property var modelData
      required property int index
      spacing: Style.space(4)

      Text {
        visible: index > 0
        anchors.verticalCenter: parent.verticalCenter
        textFormat: Text.PlainText
        text: "then"
        color: Qt.alpha(root.textColor, 0.6)
        font.family: Style.font.family
        font.pixelSize: Math.round(Style.font.bodySmall * root.fontScale)
      }

      Repeater {
        model: modelData
        delegate: Rectangle {
          required property string modelData
          implicitWidth: label.implicitWidth + Style.space(Math.round(8 * root.fontScale))
          implicitHeight: label.implicitHeight + Style.space(Math.round(3 * root.fontScale))
          radius: Style.space(4)
          color: Qt.alpha(root.textColor, 0.10)
          border.width: 1
          border.color: Qt.alpha(root.textColor, 0.35)
          Text {
            id: label
            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: parent.modelData
            color: root.textColor
            font.family: Style.font.family
            font.bold: true
            font.pixelSize: Math.round(Style.font.body * root.fontScale)
          }
        }
      }
    }
  }
}
