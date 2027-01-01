import QtQuick
import QtQuick.Layouts

Window {
    id: win
    required property var backend
    property bool windowed: false
    property string page: ""   // "", "ports", "files", "get" or "setup"
    readonly property bool detailOpen: backend.detail.id !== undefined

    width: 1280
    height: 800
    visible: true
    visibility: windowed ? Window.Windowed : Window.FullScreen
    title: "VR Port Manager"
    color: Theme.ground

    onDetailOpenChanged: detailOpen ? detail.focusPlay() : grid.forceActiveFocus()

    // The panel's size in the headset doesn't depend on its pixels, so everything scales with it.
    Item {
        id: stage
        readonly property real factor: Math.min(win.width / 1280, win.height / 800)
        width: win.width / factor
        height: win.height / factor
        scale: factor
        transformOrigin: Item.TopLeft

    RowLayout {
        anchors.fill: parent
        spacing: 0
        enabled: !message.visible && !busy.visible && !question.visible

        Rectangle {
            Layout.preferredWidth: 300
            Layout.fillHeight: true
            color: Theme.rail
            ColumnLayout {
                anchors { fill: parent; margins: 16 }
                spacing: 8
                Text {
                    visible: !portButton.visible
                    text: backend.status.port
                    color: Theme.text
                    font { pixelSize: 28; weight: Font.DemiBold }
                    Layout.leftMargin: 4
                    Layout.bottomMargin: 8
                }
                Btn {
                    id: portButton
                    Layout.fillWidth: true
                    Layout.bottomMargin: 8
                    visible: backend.ports.length > 1
                    align: Text.AlignLeft
                    text: backend.status.port
                    trailing: "Change"
                    selected: win.page === "ports"
                    rightItem: win.page === "ports" ? portShelf : grid
                    onClicked: { backend.close(); win.page = "ports"; portShelf.forceActiveFocus() }
                }
                Flickable {
                    id: railFlick
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentHeight: railList.height
                    boundsBehavior: Flickable.StopAtBounds
                Column {
                    id: railList
                    width: parent.width
                    spacing: 6
                Repeater {
                    id: rail
                    model: backend.sections
                    Btn {
                        required property var modelData
                        width: railList.width
                        onActiveFocusChanged: if (activeFocus) {
                            if (y < railFlick.contentY) railFlick.contentY = y
                            else if (y + height > railFlick.contentY + railFlick.height) railFlick.contentY = y + height - railFlick.height
                        }
                        align: Text.AlignLeft
                        color: selected || hovered ? Theme.hover : "transparent"
                        text: modelData.title
                        trailing: modelData.count
                        selected: win.page === "" && backend.section === modelData.id
                        rightItem: win.page === "ports" ? portShelf : grid
                        onClicked: { win.page = ""; backend.show(modelData.id); grid.forceActiveFocus() }
                    }
                }
                }
                }
                Btn {
                    Layout.fillWidth: true
                    align: Text.AlignLeft
                    text: "Files"
                    trailing: backend.dropped.count ? backend.dropped.count + " new" : ""
                    selected: win.page === "files"
                    onClicked: { backend.close(); win.page = "files" }
                }
                Btn {
                    Layout.fillWidth: true
                    visible: backend.hasOffers
                    align: Text.AlignLeft
                    text: "Get add-ons"
                    trailing: backend.loading.short
                    selected: win.page === "get"
                    onClicked: { backend.close(); backend.listOffers(); win.page = "get" }
                }
                Btn {
                    Layout.fillWidth: true
                    primary: true
                    visible: backend.lastPlayed.id !== undefined
                    text: "Play " + (backend.lastPlayed.title || "")
                    onClicked: backend.play(backend.lastPlayed.id)
                }
                RowLayout {
                    Layout.fillWidth: true
                    Btn { Layout.fillWidth: true; text: "Setup"; selected: win.page === "setup"; onClicked: { backend.close(); win.page = "setup" } }
                    Btn { Layout.fillWidth: true; text: "Quit"; onClicked: Qt.quit() }
                }
                Text { objectName: "version"; Layout.alignment: Qt.AlignHCenter; text: "VR Port Manager " + backend.status.version; color: Theme.quiet; font.pixelSize: Theme.small }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Shelf {
                id: grid
                visible: !win.detailOpen && win.page === ""
                focus: true
                model: backend.games
                onPicked: id => backend.open(id)
                onLeave: rail.itemAt(0).forceActiveFocus()
            }
            Shelf {
                id: portShelf
                visible: !win.detailOpen && win.page === "ports"
                model: backend.ports
                onPicked: id => { win.page = ""; backend.choosePort(id); grid.forceActiveFocus() }
                onLeave: portButton.forceActiveFocus()
            }
            Text {
                anchors { centerIn: parent }
                width: parent.width - 120
                visible: grid.visible && grid.count === 0
                text: backend.status.installed
                    ? "No games yet. Copy your game files from your computer to " + backend.dropped.folder + " on this Frame, then open Files."
                    : backend.status.port + " isn't installed on this Frame. Install it with FramePort, start it once, then come back."
                color: Theme.quiet
                font.pixelSize: Theme.body
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
            }
            Detail { id: detail; anchors.fill: parent; visible: win.detailOpen; backend: win.backend }
            Files { anchors.fill: parent; visible: win.page === "files" && !win.detailOpen; backend: win.backend }
            GetAddons { anchors.fill: parent; visible: win.page === "get" && !win.detailOpen; backend: win.backend }
            Setup { anchors.fill: parent; visible: win.page === "setup" && !win.detailOpen; backend: win.backend }
        }
    }

    Popup { id: message; visible: backend.message !== ""; text: backend.message; button: "OK"; onDone: backend.dismiss() }
    Popup { id: busy; visible: backend.busy !== ""; text: backend.busy }
    Popup {
        id: question
        visible: backend.confirm.text !== ""
        text: backend.confirm.text
        button: backend.confirm.button
        cancel: "Cancel"
        onDone: backend.answer(true)
        onCancelled: backend.answer(false)
    }
    Timer { interval: 3000; running: true; repeat: true; triggeredOnStart: true; onTriggered: backend.watch() }
    }
}
