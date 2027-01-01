"""Downloads made-up add-ons through the real interface, from a server on this computer, all in a temporary folder.
usage: python tests/ui_get_check.py <output folder>"""
import hashlib
import http.server
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

from PySide6.QtTest import QTest

import ui_tools
from test_files import BSP, PAK0, PAK1, pak_of, wad, zip_of
from ui_tools import check, click, find, finish, shot

tmp = tempfile.TemporaryDirectory()
home = Path(tmp.name)
drop = home / "VRPortDrop"
content, gate = {}, threading.Event()


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        data = content.get(self.path)
        self.send_response(200 if data else 404)
        self.send_header("Content-Length", str(len(data or b"")))
        self.end_headers()
        if data:
            self.wfile.write(data[:len(data) // 2])
            self.wfile.flush()
            gate.wait(20)
            try:
                self.wfile.write(data[len(data) // 2:])
            except OSError:
                pass  # cancelled

    def log_message(self, *args):
        pass


def wait(what, ready):
    for _ in range(200):
        if ready():
            break
        QTest.qWait(30)
        time.sleep(0.03)
    check(what, ready())


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
for name, data in (("quake/id1/pak0.pak", PAK0), ("quake/id1/pak1.pak", PAK1), ("doom/wads/DOOM.WAD", wad(b"IWAD", "E1M1")), ("quake2/pak0.pak", b"x"),
                   ("jedi/JK2/base/expanded_menu.pk3", b"x"), ("raze/raze/duke/DUKE3D.GRP", b"x"), ("doom3/base/x.cfg", b"x")):
    (home / name).parent.mkdir(parents=True, exist_ok=True)
    (home / name).write_bytes(data)
drop.mkdir()
backend, state = ui_tools.start({"quakequest": home / "quake", "questzdoom": home / "doom", "quake2quest": home / "quake2",
                                 "jkxr": home / "jedi", "razexr": home / "raze", "doom3quest": home / "doom3"},
                                "quakequest", drop, sys.argv[1], dry_run=False)
port = backend.port
for e in port.spec["get"]:
    folder = e["files"][0]
    inside = {"pak0.pak": pak_of({"progs.dat": b"x", "maps/start.bsp": BSP + bytes(600000)})}
    data = zip_of({folder + k: v for k, v in inside.items()})
    content[f"/{e['id']}.zip"] = data
    e.update(urls=[f"http://127.0.0.1:{server.server_port}/{e['id']}.zip"], size=len(data), sha256=hashlib.sha256(data).hexdigest())
first, second, third = port.spec["get"][:3]
click("Get add-ons")
check("lists everything", sum(len(g["rows"]) for g in backend.offers) == len(port.spec["get"]))
shot("30-get")
check("nothing is fetched by itself", backend.loading["id"] == "" and not (drop / ".downloads").exists())

click("Download")
wait("gets going", lambda: 0 < backend.loading["share"] < 1)
click("Download")
backend.download(third["id"])
check("one at a time", backend.loading["id"] == first["id"] and backend.offerStates[second["id"]]["text"] == "Waiting for its turn")
shot("31-get-loading")
backend.cancelDownload(third["id"])
check("a waiting one can be cancelled", backend.offerStates[third["id"]]["button"] == "Download")
backend.play("quake")
check("playing asks first", "Downloads stop" in backend.confirm["text"])
QTest.qWait(150)
click("Cancel")
check("and no keeps them going", backend.loading["id"] == first["id"])
gate.set()
wait("both arrive", lambda: backend.loading["id"] == "")
check("the add-ons are there", all((home / "quake" / e["files"][0] / "pak0.pak").is_file() for e in (first, second)))
check("says so", backend.offerStates[first["id"]] == {"text": "On this Frame", "button": ""})
check("no message", backend.message == "")
check("nothing left in the drop folder", [p for p in drop.rglob("*") if p.is_file()] == [])
check("the library has them, by name", {first["title"], second["title"]} <= {g["title"] for g in backend.port.games})
QTest.qWait(150)
focus = ui_tools.win.activeFocusItem()
check("the keyboard still has a place", focus is not None and focus.property("text") == "Download")
shot("32-get-done")

gate.clear()
backend.download(third["id"])
wait("starts again", lambda: backend.loading["share"] > 0)
click("Cancel")
gate.set()
wait("stops", lambda: backend.loading["id"] == "")
check("cancelled leaves nothing", not (home / "quake" / third["files"][0]).exists() and backend.message == ""
      and [p for p in drop.rglob("*") if p.is_file()] == [])
content[f"/{third['id']}.zip"] = bytes(third["size"])
backend.download(third["id"])
wait("a changed file is refused", lambda: "isn't the file that was checked" in backend.message)
shot("33-get-refused")
click("OK")

click("All")
backend.choosePort("questzdoom")
QTest.qWait(150)
click("Get add-ons")
shot("34-get-doom")
flick = find("Download").parentItem()
while flick.property("contentHeight") is None or flick.property("contentY") is None:
    flick = flick.parentItem()
flick.setProperty("contentY", flick.property("contentHeight") - flick.height())
shot("35-get-by-hand")
check("says what else is needed", backend.offerStates["av"]["text"] == "Also needs Doom II" and backend.offerStates["sigil"]["text"] == "")
for name, number in (("jkxr", "36"), ("razexr", "37"), ("doom3quest", "38")):
    backend.choosePort(name)
    QTest.qWait(150)
    click("Get add-ons")
    shot(f"{number}-get-{name}")
    check(f"{name} has something to show", backend.offers != [])
    if name == "jkxr":
        menu = next(e for e in backend.port.spec["by_hand"] if e["files"] and e["files"][0].endswith("expanded_menu.pk3"))
        check("what is here is listed as here", menu["title"] in [r["title"] for r in backend.offers[-1]["rows"]]
              and backend.offerStates[menu["page"]] == {"text": "On this Frame", "button": ""})
        opened = []
        ui_tools.steam.browse = lambda url: opened.append(url) or mock.Mock(poll=lambda: None)
        click("Open page")
        check("opens the page", opened == ["https://" + backend.port.spec["by_hand"][0]["page"]])
backend.choosePort("quake2quest")
QTest.qWait(150)
check("no page for a port without add-ons", find("Get add-ons") is None)
server.shutdown()
finish()
