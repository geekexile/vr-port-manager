import QtQuick
import QtQuick.Layouts

Item {
    id: root
    required property var backend
    readonly property var status: backend.status

    ColumnLayout {
        anchors { fill: parent; margins: 28 }
        spacing: 18
        Text { text: "Setup"; color: Theme.text; font { pixelSize: Theme.heading; weight: Font.DemiBold } }
        Repeater {
            model: [
                { k: root.status.port, v: root.status.installed ? "Installed, " + root.status.ready + (root.status.ready === 1 ? " game" : " games") + " ready to play" : "Not installed on this Frame" },
                { k: "Steam", v: root.status.inSteam ? root.status.port + " is in your library" : root.status.port + " isn't in your library, so Play can't start it" },
                { k: "Files", v: root.status.folder },
                { k: "Active setup", v: root.status.command || "None" }
            ]
            ColumnLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 2
                Text { text: modelData.k; color: Theme.quiet; font.pixelSize: Theme.small }
                Text { Layout.fillWidth: true; text: modelData.v; color: Theme.text; font.pixelSize: Theme.body; wrapMode: Text.WrapAnywhere }
            }
        }
        RowLayout {
            spacing: 12
            Btn { text: "Look again"; onClicked: backend.rescan() }
            Btn { text: "Go back to previous setup"; onClicked: backend.restore() }
        }
        Item { Layout.fillHeight: true }
        Text { text: "VR Port Manager " + root.status.version; color: Theme.quiet; font.pixelSize: Theme.small }
    }
}
