import QtQuick

// A scrolling grid of cards, for games and for ports.
GridView {
    id: grid
    readonly property int columns: Math.max(1, Math.floor(width / 420))
    signal picked(string id)
    signal leave()

    anchors { fill: parent; leftMargin: 20; rightMargin: 24; topMargin: 20 }
    clip: true
    cellWidth: Math.floor((width - 14) / columns)
    cellHeight: Math.floor((cellWidth - 28) * 200 / 624) + 76
    boundsBehavior: Flickable.StopAtBounds
    keyNavigationEnabled: true
    delegate: Card {
        required property var modelData
        required property int index
        width: grid.cellWidth
        height: grid.cellHeight
        game: modelData
        current: grid.activeFocus && grid.currentIndex === index
        onClicked: { grid.currentIndex = index; grid.picked(modelData.id) }
    }
    Keys.onLeftPressed: event => {
        if (currentIndex % columns === 0) leave()
        else event.accepted = false
    }
    Keys.onReturnPressed: if (currentItem) picked(model[currentIndex].id)
    Keys.onEnterPressed: if (currentItem) picked(model[currentIndex].id)
    ScrollMark { flick: grid }
}
