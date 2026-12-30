import QtQuick

// A button for laser and keyboard/controller alike.
Rectangle {
    id: root
    property string text
    property bool primary: false
    property bool selected: false
    property int align: Text.AlignHCenter
    property string trailing: ""
    readonly property alias hovered: mouse.containsMouse
    property Item rightItem: null   // where the right arrow goes, when that isn't simply the next button
    signal clicked()

    implicitWidth: label.implicitWidth + 48
    implicitHeight: Theme.target
    radius: 8
    opacity: enabled ? 1 : 0.4
    activeFocusOnTab: enabled
    color: primary ? (mouse.containsMouse ? Qt.lighter(Theme.accent, 1.12) : Theme.accent)
         : selected || mouse.containsMouse ? Theme.hover : Theme.raised
    border.width: activeFocus ? 3 : 0
    border.color: primary ? Theme.text : Theme.accent

    Text {
        id: label
        anchors { left: parent.left; right: tail.left; leftMargin: 20; rightMargin: tail.text ? 8 : 0; verticalCenter: parent.verticalCenter }
        text: root.text
        color: root.primary ? Theme.inkOnAccent : Theme.text
        font { pixelSize: Theme.body; weight: root.primary || root.selected ? Font.DemiBold : Font.Normal }
        horizontalAlignment: root.align
        elide: Text.ElideRight
    }
    Text {
        id: tail
        anchors { right: parent.right; rightMargin: 20; verticalCenter: parent.verticalCenter }
        text: root.trailing
        color: Theme.quiet
        font.pixelSize: Theme.small
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        onClicked: { root.forceActiveFocus(); root.clicked() }
    }
    function step(forward) {
        const next = nextItemInFocusChain(forward)
        if (next) next.forceActiveFocus()
    }
    Keys.onUpPressed: step(false)
    Keys.onLeftPressed: step(false)
    Keys.onDownPressed: step(true)
    Keys.onRightPressed: rightItem && rightItem.visible ? rightItem.forceActiveFocus() : step(true)
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
    Keys.onSpacePressed: clicked()
}
