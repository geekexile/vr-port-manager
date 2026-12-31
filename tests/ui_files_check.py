"""Imports and removes made-up files through the real interface, all in a temporary folder.
usage: python tests/ui_files_check.py <output folder>"""
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtTest import QTest

import ui_tools
from test_files import BSP, PAK0, PAK1, grp, pak_of, wad
from ui_tools import check, click, find, finish, shot

tmp = tempfile.TemporaryDirectory()
home = Path(tmp.name)
drop = home / "VRPortDrop"


def put(name, content):
    p = home / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(content)


def wait(what, ready):
    for _ in range(100):
        if ready():
            break
        QTest.qWait(30)
        time.sleep(0.03)  # qWait keeps Python to itself, and the import runs in a Python thread
    check(what, ready())


put("quake/id1/pak0.pak", PAK0)
put("quake/id1/config.cfg", b"bind")
put("doom/wads/DOOM2.WAD", wad(b"IWAD", "MAP01"))
put("raze/raze/duke/DUKE3D.GRP", grp())
drop.mkdir()
backend, state = ui_tools.start({"quakequest": home / "quake", "questzdoom": home / "doom", "razexr": home / "raze"},
                                "quakequest", drop, sys.argv[1], dry_run=False)
click("Files")
scan = backend.drop.scan
backend.drop.scan = lambda ports, progress: (progress(2, 17), time.sleep(1), scan(ports, progress))[-1]
backend._seen = None
backend.watch()
wait("says that it is looking", lambda: "Zip 3 of 17" in backend.dropped["checking"])
shot("19-files-looking")
backend.drop.scan = scan
wait("and stops saying so", lambda: backend.dropped["checking"] == "")
check("nothing to import yet", backend.dropped["items"] == [] and find("Import all") is None)
shot("20-files-empty")

put("VRPortDrop/Quake/id1/PAK1.PAK", PAK1)
put("VRPortDrop/Quake/rerelease/id1/pak0.pak", pak_of({"progs.dat": b"$qc_x", "maps/e1m1.bsp": BSP}))
put("VRPortDrop/DOOM2.WAD", wad(b"IWAD", "MAP01", "MAP02"))
put("VRPortDrop/scythe2.wad", wad())
put("VRPortDrop/holiday.jpg", b"jpg")
wait("new files show up by themselves", lambda: backend.dropped["count"] == 3)
shot("21-files-new")
click("Import all")
wait("import finishes", lambda: backend.busy == "" and backend.dropped["count"] == 0)
check("pak1 landed", (home / "quake/id1/pak1.pak").read_bytes() == PAK1)
check("the replaced file is kept", (drop / "Replaced/QuestZDoom/wads/DOOM2.WAD").is_file())
check("no message", backend.message == "")
check("what can't be used stays", (drop / "Quake/rerelease/id1/pak0.pak").is_file() and (drop / "holiday.jpg").is_file())
shot("22-files-imported")

click("Remove")
check("asks first", backend.confirm["text"].startswith("Remove Quake") and "Quake" in backend.confirm["text"])
shot("23-remove")
click("Cancel")
check("cancel keeps it", (home / "quake/id1/pak0.pak").is_file() and backend.confirm["text"] == "")
entry = next(e["id"] for e in backend.installedFiles if e["title"] == "Quake, first episode")
backend.askRemove(entry)
QTest.qWait(150)
click("Remove")
check("removed", not (home / "quake/id1/pak0.pak").exists() and (home / "quake/id1/config.cfg").is_file())
check("the game is no longer offered", backend.games == [])
click("All")
shot("24-no-games")
backend.choosePort("razexr")
click("All")
backend.open("duke")
QTest.qWait(150)
check("a wrong version is pointed out", backend.detail["filesOk"] is False and "doesn't know" in backend.detail["filesText"])
shot("25-wrong-version")
backend.choosePort("questzdoom")
check("the imported map pack is playable", "scythe2" in [g["id"] for g in backend.port.games if not g["missing"]])
finish()
