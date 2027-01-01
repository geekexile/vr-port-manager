"""Opens the real window and gives the checks eyes and a hand. Needs PySide6."""
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, Qt, QUrl, qInstallMessageHandler
from PySide6.QtGui import QFont, QGuiApplication, QWheelEvent
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow  # noqa: F401  (gives the window its grabWindow)
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from portmanager import steam  # noqa: E402,F401  (for the checks that stand in for it)
from portmanager.app import Backend  # noqa: E402
from portmanager.files import DropFolder  # noqa: E402
from portmanager.port import Port, State  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")  # button names such as "−"
fails, warnings = [], []
win = engine = out = None


def start(data, first, drop, folder, dry_run):
    """data: {port id: data folder}. Returns (backend, state)."""
    global win, engine, out, app, tmp
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    qInstallMessageHandler(lambda kind, ctx, text: warnings.append(text))
    app = QGuiApplication(sys.argv[:1])
    app.setFont(QFont("Noto Sans" if sys.platform != "win32" else "Segoe UI"))
    tmp = tempfile.TemporaryDirectory()
    state = State(Path(tmp.name) / "s.json")
    state.port = first
    backend = Backend([Port.load(ROOT / f"ports/{i}.json", data=d) for i, d in data.items()], state,
                      DropFolder(drop, settle=0), dry_run)
    engine = QQmlApplicationEngine()
    engine.setInitialProperties({"backend": backend, "windowed": True})
    engine.load(QUrl.fromLocalFile(str(ROOT / "portmanager/qml/Main.qml")))
    assert engine.rootObjects(), warnings
    win = engine.rootObjects()[0]
    return backend, state


def finish():
    global engine
    real = [w for w in warnings if ("qml" in w.lower() or "error" in w.lower()) and "Unable to set geometry" not in w]
    check(f"no interface warnings {real[:6]}", not real)
    engine = None
    print("FAILED" if fails else "ALL OK", fails)
    sys.exit(bool(fails))


def check(what, ok):
    print("ok  " if ok else "FAIL", what)
    if not ok:
        fails.append(what)


def shot(name):
    QTest.qWait(350)
    win.grabWindow().save(str(out / f"{name}.png"))


def find(text, item=None):
    """The visible, enabled button showing `text`."""
    item = item or win.contentItem()
    if not item.isVisible() or not item.isEnabled():
        return None
    if item.property("text") == text and item.metaObject().indexOfSignal("clicked()") >= 0:
        return item
    for c in item.childItems():
        hit = find(text, c)
        if hit:
            return hit
    return None


def click_at(p):
    QTest.mouseMove(win, p)
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, p)
    QTest.qWait(120)


def stick(x, y, step, times):
    """The thumbstick over a list: many small wheel steps."""
    p = QPointF(x, y)
    for _ in range(times):
        event = QWheelEvent(p, win.mapToGlobal(p), QPoint(), QPoint(0, step), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
        event.setTimestamp(int(time.monotonic() * 1000))
        app.sendEvent(win, event)
        QTest.qWait(11)


def click(text):
    b = find(text)
    check(f"button '{text}' is there", b is not None)
    if b:
        click_at(b.mapToScene(QPointF(b.width() / 2, b.height() / 2)).toPoint())
