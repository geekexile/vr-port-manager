import QtQuick

// One game: its 624x200 banner with the title underneath.
Item {
    id: root
    required property var game
    property bool current: false
    signal clicked()

    Rectangle {
        anchors { fill: parent; margins: 8 }
        radius: 8
        color: mouse.containsMouse || root.current ? Theme.hover : Theme.raised
        border.width: root.current ? 3 : 0
        border.color: Theme.accent

        Item {
            id: banner
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 6 }
            height: width * 200 / 624
            Image {
                anchors.fill: parent
                source: root.game.art
                asynchronous: true
                fillMode: Image.PreserveAspectCrop
                sourceSize.width: 624
                opacity: root.game.ready ? 1 : 0.35
            }
            Rectangle {
                anchors.fill: parent
                visible: root.game.art === ""
                color: Theme.rail
                Text {
                    anchors { fill: parent; margins: 16 }
                    text: root.game.title
                    color: Theme.quiet
                    font { pixelSize: Theme.heading; weight: Font.DemiBold }
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
            }
        }
        Text {
            anchors { left: parent.left; right: parent.right; top: banner.bottom; bottom: parent.bottom; leftMargin: 14; rightMargin: 14 }
            text: root.game.title
            color: Theme.text
            font.pixelSize: Theme.body
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        onClicked: root.clicked()
    }
}
