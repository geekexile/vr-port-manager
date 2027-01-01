import QtQuick

// A scroll bar wide enough to grab with a laser. It also makes the thumbstick scroll the list.
Rectangle {
    id: bar
    required property var flick
    parent: flick
    anchors.right: parent.right
    width: 10
    radius: 5
    visible: flick.visibleArea.heightRatio < 1
    height: Math.max(48, flick.height * flick.visibleArea.heightRatio)
    y: flick.contentHeight > flick.height
       ? (flick.contentY - flick.originY) / (flick.contentHeight - flick.height) * (flick.height - height) : 0
    color: grab.containsMouse || grab.pressed ? Theme.accent : Theme.line
    WheelHandler {
        // The stick arrives as a stream of small wheel steps. A Flickable takes those for a slow wheel and barely moves.
        parent: bar.flick
        target: null
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onWheel: event => {
            const top = bar.flick.originY
            bar.flick.cancelFlick()
            bar.flick.contentY = Math.max(top, Math.min(top + bar.flick.contentHeight - bar.flick.height,
                                                        bar.flick.contentY - (event.pixelDelta.y || event.angleDelta.y)))
        }
    }
    MouseArea {
        id: grab
        anchors { fill: parent; leftMargin: -14 }
        hoverEnabled: true
        preventStealing: true
        property real from
        onPressed: mouse => from = mouse.y
        onPositionChanged: mouse => {
            if (!pressed) return
            const y = Math.max(0, Math.min(bar.y + mouse.y - from, bar.flick.height - bar.height))
            bar.flick.contentY = bar.flick.originY + y / (bar.flick.height - bar.height) * (bar.flick.contentHeight - bar.flick.height)
        }
    }
}
