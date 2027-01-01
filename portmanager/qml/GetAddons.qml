import QtQuick
import QtQuick.Layouts

// Free add-ons for the current port. Nothing is fetched until its button is pressed.
FocusScope {
    id: root
    required property var backend
    property Item last: null   // the button that was used last

    // A button goes away when its download is done; someone without a laser would be left without a place.
    Connections {
        target: backend
        function onOfferStatesChanged() { Qt.callLater(root.keepPlace) }
    }
    function keepPlace() {
        const now = root.Window.activeFocusItem
        if (!root.visible || !last || last.visible || now && now.clicked && now.visible) return
        const next = last.nextItemInFocusChain(true)
        if (next) next.forceActiveFocus()
    }

    ColumnLayout {
        anchors { fill: parent; margins: 28; rightMargin: 24 }
        spacing: 14
        Text {
            Layout.preferredHeight: Theme.target
            verticalAlignment: Text.AlignVCenter
            text: "Get add-ons"
            color: Theme.text
            font { pixelSize: Theme.heading; weight: Font.DemiBold }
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
            Connections {
                target: backend
                function onOffersChanged() { flick.contentY = 0 }
            }
            Column {
                id: list
                width: flick.width - 18
                spacing: 8
                Text {
                    width: parent.width
                    text: "Free add-ons for " + backend.status.port + ", fetched from where their makers or an archive offer them. Each download is checked before it is installed."
                    color: Theme.text
                    font.pixelSize: Theme.body
                    wrapMode: Text.Wrap
                }
                Repeater {
                    model: backend.offers
                    Column {
                        id: group
                        required property var modelData
                        width: list.width
                        spacing: 8
                        Text { text: group.modelData.title; color: Theme.quiet; font.pixelSize: Theme.small; topPadding: 14 }
                        Text {
                            width: parent.width
                            visible: text !== ""
                            text: group.modelData.text
                            color: Theme.text
                            font.pixelSize: Theme.small
                            wrapMode: Text.Wrap
                        }
                        Repeater {
                            model: group.modelData.rows
                            FileRow {
                                id: row
                                required property var modelData
                                readonly property var state_: backend.offerStates[modelData.id] || { text: "", button: "" }
                                readonly property bool loading: modelData.id !== "" && backend.loading.id === modelData.id
                                width: group.width
                                title: modelData.title
                                text: modelData.about + (loading ? "\n" + backend.loading.text : state_.text ? "\n" + state_.text : "")
                                share: loading ? backend.loading.share : 0
                                button: state_.button
                                onClicked: button === "Cancel" ? backend.cancelDownload(modelData.id) : backend.download(modelData.id)
                                action.onActiveFocusChanged: if (action.activeFocus) { root.last = action; flick.reveal(row) }
                            }
                        }
                    }
                }
            }
            ScrollMark { flick: flick }
        }
    }
}
