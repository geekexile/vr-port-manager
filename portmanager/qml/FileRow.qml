import QtQuick

// A file or a set of files, with the one thing to do about it.
Rectangle {
    id: root
    property string title
    property string text
    property string button
    property bool problem: false
    property real share: 0   // how much of it has arrived; 0 shows no bar
    signal clicked()
    readonly property alias action: act

    implicitHeight: Math.max(84, words.height + 24)
    radius: 8
    color: Theme.raised
    Rectangle {
        anchors { left: parent.left; bottom: parent.bottom }
        visible: root.share > 0
        width: parent.width * root.share
        height: 5
        radius: 2
        color: Theme.accent
    }
    Column {
        id: words
        anchors { left: parent.left; right: act.visible ? act.left : parent.right; leftMargin: 20; rightMargin: 20; verticalCenter: parent.verticalCenter }
        spacing: 2
        Text { width: parent.width; text: root.title; color: Theme.text; font.pixelSize: Theme.body; elide: Text.ElideRight }
        Text { width: parent.width; text: root.text; color: root.problem ? Theme.accent : Theme.quiet; font.pixelSize: Theme.small; wrapMode: Text.Wrap }
    }
    Btn {
        id: act
        visible: root.button !== ""
        anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
        color: hovered ? Theme.line : Theme.hover
        text: root.button
        onClicked: root.clicked()
    }
}
