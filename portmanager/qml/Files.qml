import QtQuick
import QtQuick.Layouts

// What waits in the drop folder, and what the current port has on this Frame.
FocusScope {
    id: root
    required property var backend
    readonly property var dropped: backend.dropped
    readonly property bool busy: root.dropped.waiting || root.dropped.checking !== ""

    ColumnLayout {
        anchors { fill: parent; margins: 28; rightMargin: 24 }
        spacing: 14
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.target
            Text { Layout.fillWidth: true; text: "Files"; color: Theme.text; font { pixelSize: Theme.heading; weight: Font.DemiBold } }
            Btn { primary: true; visible: root.dropped.count > 1 && !root.busy; text: "Import all"; onClicked: backend.importAll() }
        }
        Flickable {
            id: flick
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentHeight: list.height
            boundsBehavior: Flickable.StopAtBounds
            function reveal(item) {
                const y = item.mapToItem(list, 0, 0).y
                if (y < contentY) contentY = y
                else if (y + item.height > contentY + height) contentY = y + item.height - height
            }
            Column {
                id: list
                width: flick.width - 18
                spacing: 8
                Text { text: "New in the drop folder"; color: Theme.quiet; font.pixelSize: Theme.small }
                Text {
                    width: parent.width
                    visible: root.busy || root.dropped.items.length === 0
                    text: root.dropped.waiting ? "Files are still arriving."
                        : root.dropped.checking !== "" ? root.dropped.checking
                        : "Nothing to import. Copy game files, folders or zips from your computer to " + root.dropped.folder + " on this Frame, and they show up here."
                    color: Theme.text
                    font.pixelSize: Theme.body
                    wrapMode: Text.Wrap
                    bottomPadding: 8
                }
                Repeater {
                    model: root.dropped.items
                    FileRow {
                        id: fresh
                        required property var modelData
                        width: list.width
                        title: modelData.title
                        text: modelData.text
                        problem: modelData.problem
                        button: modelData.can && !root.busy ? modelData.button : ""
                        onClicked: backend.importItem(modelData.id)
                        action.onActiveFocusChanged: if (action.activeFocus) flick.reveal(fresh)
                    }
                }
                Text {
                    width: parent.width
                    visible: root.dropped.unknown !== ""
                    text: "Not recognized: " + root.dropped.unknown
                    color: Theme.quiet
                    font.pixelSize: Theme.small
                    wrapMode: Text.Wrap
                }
                Text { text: backend.status.port + " on this Frame · " + backend.installedSize; color: Theme.quiet; font.pixelSize: Theme.small; topPadding: 20 }
                Repeater {
                    model: backend.installedFiles
                    FileRow {
                        id: row
                        required property var modelData
                        width: list.width
                        title: modelData.title
                        text: modelData.text
                        problem: modelData.problem
                        button: "Remove"
                        onClicked: backend.askRemove(modelData.id)
                        action.onActiveFocusChanged: if (action.activeFocus) flick.reveal(row)
                    }
                }
            }
            ScrollMark { flick: flick }
        }
    }
}
