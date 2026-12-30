import QtQuick

// Covers the window with one message; with a button it waits for the player.
Rectangle {
    id: root
    property string text
    property string button: ""
    property string cancel: ""   // with it, this is a question, and it starts on the harmless answer
    signal done()
    signal cancelled()

    anchors.fill: parent
    color: "#f5101214"
    onVisibleChanged: if (visible && button) (cancel ? no : ok).forceActiveFocus()
    MouseArea { anchors.fill: parent; hoverEnabled: true; onWheel: wheel => wheel.accepted = true }
    Column {
        anchors.centerIn: parent
        width: Math.min(parent.width - 120, 900)
        spacing: 32
        Text {
            width: parent.width
            text: root.text
            color: Theme.text
            font.pixelSize: root.button ? Theme.body : Theme.heading
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 16
            Btn { id: no; visible: root.cancel !== ""; text: root.cancel; onClicked: root.cancelled() }
            Btn { id: ok; visible: root.button !== ""; text: root.button; onClicked: root.done() }
        }
    }
    Keys.onEscapePressed: if (cancel) cancelled(); else if (button) done()
}
