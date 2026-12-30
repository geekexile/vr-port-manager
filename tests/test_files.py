"""Recognizing, importing, checking and removing data files, with small made-up files in the real formats."""
import io
import os
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from portmanager import files  # noqa: E402
from portmanager.files import DropFolder, check_file, check_game, installed, remove  # noqa: E402
from portmanager.port import Port, PortError  # noqa: E402

BSP = b"\x1d\0\0\0map"


def wad(kind=b"PWAD", *lumps):
    return kind + struct.pack("<ii", len(lumps), 12) + b"".join(struct.pack("<ii8s", 0, 0, n.encode()) for n in lumps)


def pak(**extra):
    return pak_of({k.replace("__", "/").replace("_", "."): v for k, v in extra.items()})


def pak_of(content):
    body, table = b"", b""
    for name, data in content.items():
        table += struct.pack("<56sii", name.encode(), 12 + len(body), len(data))
        body += data
    return b"PACK" + struct.pack("<ii", 12 + len(body), len(table)) + body + table


def grp(name="A.CON", data=b"x"):
    return b"KenSilverman" + struct.pack("<I12sI", 1, name.encode(), len(data)) + data


def zipped(**content):
    return zip_of({k.replace("__", "/").replace("_", "."): v for k, v in content.items()})


def zip_of(content):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in content.items():
            z.writestr(n, d)
    return b.getvalue()


PAK0 = pak_of({"progs.dat": b"code", "maps/e1m1.bsp": BSP})
PAK1 = pak_of({"maps/e2m1.bsp": BSP})


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.drop = DropFolder(self.home / "drop", settle=0)
        self.drop.path.mkdir()
        self.doom, self.quake, self.raze = self.ports = [
            Port.load(ROOT / f"ports/{i}.json", data=self.home / i) for i in ("questzdoom", "quakequest", "razexr")]
        for p in self.ports:
            p.data.mkdir()

    def put(self, name, content, base=None):
        p = (base or self.drop.path) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        for port in self.ports:
            port.rescan()

    def scan(self):
        self.items, self.unknown = self.drop.scan(self.ports)
        return {i.title: i for i in self.items}

    def bring_all(self):
        for i in list(self.scan().values()):
            self.drop.bring(i, self.ports)

    def tree(self, port):
        return sorted(p.relative_to(port.data).as_posix() for p in port.data.rglob("*") if p.is_file())

    def left(self):
        return sorted(p.relative_to(self.drop.path).as_posix() for p in self.drop.path.rglob("*") if p.is_file())


class Recognize(Base):
    def test_quake_paks_by_content(self):
        self.put("a/PAK0.PAK", PAK0)
        self.put("a/pak1.pak", PAK1)
        self.put("b/pak0.pak", pak_of({"progs.dat": b"", "maps/hip1m1.bsp": BSP}))
        self.put("c/pak0.pak", pak_of({"progs.dat": b"", "maps/r1m1.bsp": BSP}))
        self.bring_all()
        self.assertEqual(self.tree(self.quake), ["hipnotic/pak0.pak", "id1/pak0.pak", "id1/pak1.pak", "rogue/pak0.pak"])
        self.assertEqual(self.left(), [])
        self.assertEqual([p.name for p in self.drop.path.iterdir()], [], "empty folders are tidied up")
        self.assertEqual([g["title"] for g in self.quake.games if g["missing"]], [])

    def test_rerelease_and_other_games_are_refused(self):
        self.put("re/pak0.pak", pak_of({"progs.dat": b"..$qc_item..", "maps/hip1m1.bsp": BSP}))
        self.put("re2/pak0.pak", pak_of({"progs.dat": b"", "maps/e1m1.bsp": BSP, "maps/e2m1.bsp": BSP}))
        self.put("baseq2/pak1.pak", pak_of({"maps/q2dm1.bsp": b"IBSP"}))
        self.put("valve/pak0.pak", pak_of({"maps/c0a0.bsp": b"\x1e\0\0\0"}))
        self.put("gfx.wad", b"WAD2" + bytes(20))
        self.put("letter.pdf", b"%PDF")
        self.scan()
        self.assertEqual([i.state for i in self.items], ["problem", "problem"])
        self.assertIn("re-release", self.items[0].problem)
        self.assertEqual(sorted(self.unknown), ["baseq2/pak1.pak", "gfx.wad", "letter.pdf", "valve/pak0.pak"])
        with self.assertRaises(PortError):
            self.drop.bring(self.items[0], self.ports)

    def test_quake_mod_folder(self):
        self.put("Arcane 1.5/progs.dat", b"code")
        self.put("Arcane 1.5/maps/start.bsp", BSP)
        self.put("Arcane 1.5/setup.exe", b"MZ")
        self.put("id1/pak0.pak", PAK0)
        self.bring_all()
        self.assertEqual(self.tree(self.quake), ["Arcane 1_5/maps/start.bsp", "Arcane 1_5/progs.dat", "id1/pak0.pak"])
        g = self.quake.game("folder:Arcane 1_5")
        self.assertEqual(self.quake.command(g, self.quake.spec["defaults"]), 'quake -game "Arcane 1_5"')

    def test_doom_files(self):
        self.put("doom2.wad", wad(b"IWAD", "MAP01"))
        self.put("some/btsx_e1a.wad", wad())
        self.put("mymap.wad", wad())
        self.put("other.wad", wad(b"IWAD"))
        self.put("Ultimate-Cheat-Menu.zip", zipped(zscript_txt=b"x"))
        self.put("newmod.zip", zipped(ZSCRIPT=b"x", maps__m_wad=wad()))
        self.put("download.zip", zip_of({"readme.txt": b"hi", "wads/scythe2.wad": wad()}))
        self.put("photos.zip", zipped(a_jpg=b"x"))
        self.bring_all()
        self.assertEqual(self.tree(self.doom), ["mods/Ultimate-Cheat-Menu.zip", "mods/btsx_e1a.wad", "mods/mymap.wad",
                                                "mods/newmod.zip", "mods/scythe2.wad", "wads/DOOM2.WAD", "wads/other.wad"])
        self.assertEqual(self.left(), ["Imported/download.zip", "photos.zip"])

    def test_raze_files(self):
        self.put("d3d/duke3d.grp", grp())
        self.put("d3d/GAME.CON", b"loose")
        self.put("sw/SW.GRP", grp())
        self.put("sw/music/track02.ogg", b"ogg")
        for n in ("BLOOD.RFF", "BLOOD.INI", "GUI.RFF", "SOUNDS.RFF", "SURFACE.DAT", "TILES000.ART", "TILES017.ART", "VOXEL.DAT", "BLOOD.EXE"):
            self.put("One Unit/" + n, b"x")
        self.put("One Unit/addons/Cryptic Passage/cryptic.ini", b"x")
        self.put("One Unit/addons/Cryptic Passage/cp01.map", b"x")
        self.bring_all()
        have = self.tree(self.raze)
        self.assertIn("raze/duke/duke3d.grp", have)
        self.assertIn("raze/shadowwarrior/music/track02.ogg", have)
        self.assertIn("raze/blood/addons/Cryptic Passage/CP01.MAP", have)
        self.assertNotIn("raze/blood/BLOOD.EXE", have)
        self.assertEqual({g["id"] for g in self.raze.games if not g["missing"]}, {"duke", "shadowwarrior", "blood", "cryptic"})
        self.assertEqual(self.left(), ["One Unit/BLOOD.EXE", "d3d/GAME.CON"])

    def test_cryptic_passage_zip_goes_to_its_own_folder(self):
        self.put("cp.zip", zip_of({"CRYPTIC.INI": b"x", "CP01.MAP": b"x", "CP02.MAP": b"x", "CPART07.AR_": b"x"}))
        self.bring_all()
        self.assertIn("raze/blood/cryptic/CPART07.AR_", self.tree(self.raze))

    def test_the_two_redneck_games_differ_by_size(self):
        rules = [r for r in self.raze.spec["imports"] if r["main"] == "REDNECK.GRP"]
        self.assertEqual([r["to"] for r in rules], ["raze/rampage", "raze/ridesagain"])
        rules[1]["size"] = len(grp())
        self.put("REDNECK.GRP", grp())
        self.bring_all()
        self.assertEqual(self.tree(self.raze), ["raze/ridesagain/REDNECK.GRP"])


class Import(Base):
    def test_nothing_is_overwritten(self):
        self.put("wads/Doom2.wad", wad(b"IWAD", "MAP01"), self.doom.data)
        self.put("DOOM2.WAD", wad(b"IWAD", "MAP01", "MAP02"))
        item = self.scan()["Doom II"]
        self.assertEqual(item.state, "replaces")
        self.drop.bring(item, self.ports)
        self.assertEqual(self.tree(self.doom), ["wads/Doom2.wad"], "the name that was there stays")
        self.assertEqual((self.doom.data / "wads/Doom2.wad").read_bytes(), wad(b"IWAD", "MAP01", "MAP02"))
        self.assertEqual((self.drop.path / "Replaced/QuestZDoom/wads/Doom2.wad").read_bytes(), wad(b"IWAD", "MAP01"))

    def test_already_there(self):
        self.put("id1/pak0.pak", PAK0, self.quake.data)
        self.put("pak0.pak", PAK0)
        item = self.scan()["Quake, first episode"]
        self.assertEqual(item.state, "have")
        self.drop.bring(item, self.ports)
        self.assertEqual(self.left(), ["Imported/pak0.pak"])
        self.assertEqual(self.scan(), {})

    def test_damaged_files_stay(self):
        self.put("cut.wad", wad(b"PWAD", "A", "B")[:-5])
        self.put("pak0.pak", PAK0[:-9])
        self.put("DUKE3D.GRP", grp(data=b"long")[:-1])
        self.scan()
        self.assertEqual({i.state for i in self.items}, {"problem"})
        self.assertEqual(len(self.items), 3)

    def test_the_same_file_twice(self):
        self.put("a/scythe2.wad", wad())
        self.put("b/scythe2.wad", wad(b"PWAD", "X"))
        self.scan()
        self.assertEqual([i.state for i in self.items], ["new", "problem"])

    def test_port_not_installed(self):
        self.quake.data.rmdir()
        self.put("pak0.pak", PAK0)
        self.assertIn("isn't installed", self.scan()["Quake, first episode"].problem)

    def test_bad_zip_paths_are_ignored(self):
        self.put("evil.zip", zip_of({"../../evil.wad": wad(), "ok/good.wad": wad()}))
        self.bring_all()
        self.assertEqual(self.tree(self.doom), ["mods/good.wad"])
        self.assertFalse(list(self.home.rglob("evil.wad")))

    def test_damaged_zip_member_leaves_nothing_behind(self):
        data = bytearray(zip_of({"good.wad": wad(b"PWAD", "LONGNAME")}))
        data[data.find(b"LONGNAME")] ^= 1
        self.put("x.zip", bytes(data))
        with self.assertRaises((PortError, files.Broken)):
            for i in self.drop.scan(self.ports)[0] or [self.fail()]:
                self.drop.bring(i, self.ports)
        self.assertEqual(self.tree(self.doom), [])

    def test_waits_for_files_that_are_still_arriving(self):
        self.put("a.wad", wad())
        self.drop.settle = 60
        self.assertTrue(self.drop.arriving(self.drop.fingerprint()))
        self.drop.settle = 0
        self.assertFalse(self.drop.arriving(self.drop.fingerprint()))


class CheckAndRemove(Base):
    def test_editions(self):
        self.put("wads/DOOM.WAD", wad(b"IWAD", "E1M1"), self.doom.data)
        self.assertEqual(check_file(self.doom, "wads/DOOM.WAD"), ("note", "Shareware: one episode"))
        self.put("wads/DOOM.WAD", wad(b"IWAD", "E1M1", "E2M1", "E4M1"), self.doom.data)
        self.assertEqual(check_game(self.doom, self.doom.game("doom"))[0], "ok")
        self.put("raze/duke/DUKE3D.GRP", grp(), self.raze.data)
        self.assertEqual(check_game(self.raze, self.raze.game("duke"))[0], "bad")
        with open(self.raze.data / "raze/duke/DUKE3D.GRP", "wb") as f:
            f.truncate(44356548)
        self.assertEqual(check_file(self.raze, "raze/duke/DUKE3D.GRP"), ("ok", "Duke Nukem 3D: Atomic Edition"))

    def test_addon_needs_the_right_base_game(self):
        for n, size in (("DUKE3D.GRP", 26524524), ("DUKEDC.GRP", 8410183)):
            self.put("raze/duke/" + n, b"", self.raze.data)
            with open(self.raze.data / "raze/duke" / n, "wb") as f:
                f.truncate(size)
        state, text = check_game(self.raze, self.raze.game("dukedc"))
        self.assertEqual(state, "bad")
        self.assertIn("Atomic Edition", text)

    def test_wrong_pack_in_the_folder(self):
        self.put("hipnotic/pak0.pak", PAK0, self.quake.data)
        self.assertEqual(check_file(self.quake, "hipnotic/pak0.pak")[0], "bad")

    def test_remove_only_what_was_asked(self):
        self.put("id1/pak0.pak", PAK0, self.quake.data)
        self.put("arcane/progs.dat", b"x", self.quake.data)
        self.put("arcane/maps/a.bsp", BSP, self.quake.data)
        self.put("arcane/s0.sav", b"save", self.quake.data)
        entry = next(e for e in installed(self.quake) if e["title"] == "Quake mod: arcane")
        self.assertEqual(entry["games"], ["arcane"])
        remove(self.quake, entry["id"])
        self.assertEqual(self.tree(self.quake), ["arcane/s0.sav", "id1/pak0.pak"])
        self.assertEqual([g["title"] for g in self.quake.games if g["group"] == "found"], [])

    def test_blood_is_one_portion_and_duke_is_several(self):
        for n in ("blood/BLOOD.RFF", "blood/music/a.ogg", "duke/DUKE3D.GRP", "duke/DUKEDC.GRP", "duke/readme.txt"):
            self.put("raze/" + n, b"x", self.raze.data)
        sets = {e["title"]: e["files"] for e in installed(self.raze)}
        self.assertEqual(sets["Blood"], ["raze/blood/BLOOD.RFF", "raze/blood/music/a.ogg"])
        self.assertEqual(sets["Duke It Out in D.C."], ["raze/duke/DUKEDC.GRP"])
        remove(self.raze, "raze/blood/BLOOD.RFF")
        self.assertTrue((self.raze.data / "raze/blood").is_dir(), "the port's own folder stays")
        self.assertFalse((self.raze.data / "raze/blood/music").exists())
        with self.assertRaises(PortError):
            remove(self.raze, "raze/blood/BLOOD.RFF")

    def test_a_pk3_can_be_a_7zip_file(self):
        whole = b"7z\xbc\xaf\x27\x1c\0\3" + struct.pack("<IQQI", 0, 5, 4, 0) + bytes(9)
        self.put("wads/rott_tc_full.pk3", whole, self.doom.data)
        self.assertEqual(check_file(self.doom, "wads/rott_tc_full.pk3"), ("ok", ""))
        self.put("wads/rott_tc_full.pk3", whole[:-1], self.doom.data)
        self.assertEqual(check_file(self.doom, "wads/rott_tc_full.pk3")[0], "bad")
        self.put("other.pk3", whole)
        self.assertEqual(self.scan()["other.pk3"].state, "new")

    def test_who_uses_a_file(self):
        self.put("wads/DOOM2.WAD", wad(b"IWAD", "MAP01"), self.doom.data)
        self.put("mods/scythe2.wad", wad(), self.doom.data)
        e = {e["title"]: e for e in installed(self.doom)}
        self.assertEqual(e["Doom II"]["games"], ["Doom II", "Scythe 2"])


if __name__ == "__main__":
    unittest.main()
