pragma Singleton
import QtQuick

QtObject {
    readonly property color ground: "#15171a"
    readonly property color rail: "#1c1f23"
    readonly property color raised: "#282c32"
    readonly property color hover: "#353a42"
    readonly property color line: "#3a4048"
    readonly property color text: "#f0ede6"
    readonly property color quiet: "#a9adb3"
    readonly property color accent: "#e8a33a"   // the status bar's amber
    readonly property color inkOnAccent: "#1c1406"
    readonly property int body: 22
    readonly property int small: 18
    readonly property int heading: 34
    readonly property int target: 64            // smallest thing a shaky laser should have to hit
}
