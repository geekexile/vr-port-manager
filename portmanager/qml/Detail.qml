import QtQuick
import QtQuick.Layouts

FocusScope {
    id: root
    required property var backend
    readonly property var game: backend.detail

    function focusPlay() { playButton.forceActiveFocus() }

    RowLayout {
        anchors { fill: parent; margins: 28 }
        spacing: 32

        ColumnLayout {
            Layout.fillWidth: false
            Layout.preferredWidth: root.width * 0.54
            Layout.fillHeight: true
            spacing: 18

            RowLayout {
                Layout.fillWidth: true
                Btn { text: "Back"; onClicked: backend.close() }
                Item { Layout.fillWidth: true }
                Btn { text: "Reset choices"; visible: root.game.customised === true; onClicked: backend.resetGame() }
            }
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: visible ? width * 200 / 624 : 0
                visible: !!root.game.art
                Image { anchors.fill: parent; source: root.game.art || ""; asynchronous: true; fillMode: Image.PreserveAspectCrop }
            }
            Text {
                Layout.fillWidth: true
                text: root.game.title || ""
                color: Theme.text
                font { pixelSize: Theme.heading; weight: Font.DemiBold }
                wrapMode: Text.Wrap
            }
            Text {
                Layout.fillWidth: true
                visible: text !== ""
                text: root.game.ready === false ? "Missing on this Frame: " + root.game.missing.join(", ") : (root.game.note || "")
                color: Theme.quiet
                font.pixelSize: Theme.small
                wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Btn {
                    id: playButton
                    Layout.fillWidth: true
                    implicitHeight: 84
                    primary: true
                    text: "Play"
                    enabled: root.game.ready === true
                    onClicked: backend.play(root.game.id)
                }
                Btn {
                    implicitHeight: 84
                    selected: root.game.favourite === true
                    text: root.game.favourite ? "Remove favorite" : "Add favorite"
                    onClicked: backend.toggleFavourite(root.game.id)
                }
            }
            Text {
                Layout.fillWidth: true
                visible: text !== ""
                text: root.game.filesText || ""
                color: root.game.filesOk ? Theme.quiet : Theme.accent
                font.pixelSize: Theme.small
                wrapMode: Text.Wrap
            }
            Text {
                Layout.fillWidth: true
                visible: root.game.hasSharpness === false
                text: "Sharpness is in the game's own VR options."
                color: Theme.quiet
                font.pixelSize: Theme.small
                wrapMode: Text.Wrap
            }
            RowLayout {
                visible: root.game.hasSharpness === true
                Layout.fillWidth: true
                spacing: 10
                Text { Layout.fillWidth: true; text: "Sharpness"; color: Theme.text; font.pixelSize: Theme.body }
                Btn { implicitWidth: Theme.target; text: "−"; enabled: root.game.supersampling > 0.5; onClicked: backend.stepSharpness(-1) }
                Text {
                    Layout.preferredWidth: 76
                    text: root.game.supersampling ? Math.round(root.game.supersampling * 100) + "%" : ""
                    color: Theme.text
                    font.pixelSize: Theme.body
                    horizontalAlignment: Text.AlignHCenter
                }
                Btn { implicitWidth: Theme.target; text: "+"; enabled: root.game.supersampling < 1.5; onClicked: backend.stepSharpness(1) }
            }
            RowLayout {
                visible: root.game.hasMsaa === true
                Layout.fillWidth: true
                spacing: 10
                Text { Layout.fillWidth: true; text: "Smooth edges"; color: Theme.text; font.pixelSize: Theme.body }
                Repeater {
                    model: [{ v: 1, t: "Off" }, { v: 2, t: "2x" }, { v: 4, t: "4x" }]
                    Btn {
                        required property var modelData
                        implicitWidth: 78
                        text: modelData.t
                        selected: root.game.msaa === modelData.v
                        border { width: selected || activeFocus ? 3 : 0; color: Theme.accent }
                        onClicked: backend.setMsaa(modelData.v)
                    }
                }
            }
            Item { Layout.fillHeight: true }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            opacity: root.game.modGroups && root.game.modGroups.length ? 1 : 0   // keeps its place, so the page looks the same for every port
            enabled: opacity > 0
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.target
                Text { Layout.fillWidth: true; text: "Mods"; color: Theme.text; font { pixelSize: Theme.heading; weight: Font.DemiBold } }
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
                    width: flick.width - 14
                    spacing: 8
                    Repeater {
                        // Only the number of rows comes from here: rebuilding them on every toggle would lose the focus.
                        model: root.game.modGroups ? root.game.modGroups.length : 0
                        Column {
                            id: group
                            required property int index
                            readonly property var info: (root.game.modGroups || [])[index] || { title: "", mods: [] }
                            width: list.width
                            spacing: 6
                            Text { text: group.info.title; color: Theme.quiet; font.pixelSize: Theme.small; topPadding: 8 }
                            Repeater {
                                model: group.info.mods.length
                                Btn {
                                    id: row
                                    required property int index
                                    readonly property var mod: group.info.mods[index] || { title: "", on: false, present: false, file: "" }
                                    width: group.width
                                    align: Text.AlignLeft
                                    text: mod.title
                                    enabled: mod.present
                                    selected: mod.on
                                    trailing: mod.game ? "Open" : !mod.present ? "Not on this Frame" : mod.on ? "On" : "Off"
                                    onActiveFocusChanged: if (activeFocus) flick.reveal(row)
                                    onClicked: if (mod.game) { flick.contentY = 0; const id = mod.game; root.focusPlay(); backend.open(id) } else backend.toggleMod(mod.file)
                                    Rectangle {
                                        width: 5; height: parent.height - 20; radius: 2
                                        anchors { left: parent.left; leftMargin: 6; verticalCenter: parent.verticalCenter }
                                        color: Theme.accent
                                        visible: row.mod.on
                                    }
                                }
                            }
                        }
                    }
                }
                ScrollMark { flick: flick }
            }
        }
    }
    Keys.onEscapePressed: backend.close()
    Keys.onBackPressed: backend.close()
}
