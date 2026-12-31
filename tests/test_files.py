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

BSP3 = b"IBSP\x2e\0\0\0map"
BSPJ = b"RBSP\1\0\0\0map"
BSP = b"\x1d\0\0\0map"
BSPH = b"\x1e\0\0\0" + bytes(120)
WAD3 = b"WAD3" + struct.pack("<ii", 0, 12)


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
        self.doom, self.quake, self.raze, self.quake3, self.jedi, self.half = self.ports = [
            Port.load(ROOT / f"ports/{i}.json", data=self.home / i) for i in ("questzdoom", "quakequest", "razexr", "quake3quest", "jkxr", "lambda1vr")]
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
        self.put("unknown/pak0.pak", pak_of({"maps/dm1.bsp": BSPH}))
        self.put("gfx.wad", b"WAD2" + bytes(20))
        self.put("letter.pdf", b"%PDF")
        self.scan()
        self.assertEqual([i.state for i in self.items], ["problem", "problem"])
        self.assertIn("re-release", self.items[0].problem)
        self.assertEqual(sorted(self.unknown), ["baseq2/pak1.pak", "gfx.wad", "letter.pdf", "unknown/pak0.pak"])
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

    def quake3_paks(self):
        """Made-up paks with their sizes put in the catalogue, because the real ones are recognized by size."""
        paks = [zip_of({"maps/q3ctf1.bsp": BSP3})] + [zip_of({"vm/ui.qvm": b"x" * i}) for i in range(1, 9)]
        for k, p in zip(self.quake3.spec["paks"], paks):
            k["size"] = len(p)
        return paks

    def test_quake3_with_team_arena(self):
        for i, p in enumerate(self.quake3_paks()):
            self.put(f"Quake III Arena/baseq3/{'PAK0.PK3' if not i else f'pak{i}.pk3'}", p)
        self.put("Quake III Arena/quake3.exe", b"MZ")
        self.put("Quake III Arena/baseq3/mymap.pk3", zip_of({"maps/mymap.bsp": BSP3}))
        for i in range(4):
            self.put(f"Quake III Arena/missionpack/pak{i}.pk3", zip_of({"vm/ui.qvm": b"y", **({} if i else {"maps/mpteam1.bsp": BSP3})}))
        self.assertEqual(sorted(self.scan()), ["Quake III Arena", "Team Arena", "mymap.pk3"])
        self.bring_all()
        self.assertEqual(self.tree(self.quake3), ["baseq3/mymap.pk3", *(f"baseq3/pak{i}.pk3" for i in range(9)),
                                                  *(f"missionpack/pak{i}.pk3" for i in range(4))])
        self.assertEqual([g["title"] for g in self.quake3.games if g["missing"]], [])
        self.assertEqual(self.left(), ["Quake III Arena/quake3.exe"])

    def test_quake3_maps_and_mods(self):
        one = zip_of({"maps/one.bsp": BSP3, "sprites/a.tga": b"x"})
        self.put("one.zip", zip_of({"one.pk3": one, "readme.txt": b"hi"}))
        self.put("announcer.pk3", zip_of({"sound/feedback/fight.wav": b"x"}))
        self.put("pack/lvl.pk3", zip_of({"scripts/arenas.txt": b"x"}))
        self.put("pack/description.txt", b"The pack")
        self.put("cpma.zip", zip_of({"z-cpma.pk3": zip_of({"vm/cgame.qvm": b"x"}), "cfg/a.cfg": b"x", "setup.exe": b"MZ"}))
        self.bring_all()
        self.assertEqual(self.tree(self.quake3), ["baseq3/announcer.pk3", "baseq3/one.pk3", "cpma/cfg/a.cfg", "cpma/z-cpma.pk3",
                                                  "pack/description.txt", "pack/lvl.pk3"])
        self.assertEqual({g["title"] for g in self.quake3.games if g["group"] == "found"}, {"cpma", "The pack"})
        self.assertEqual(self.tree(self.doom), [])

    def test_pk3_files_of_other_games_and_wrong_paks(self):
        self.quake3_paks()
        self.put("rtcw.pk3", zip_of({"maps/escape1.bsp": b"IBSP\x2f\0\0\0", "scripts/a.shader": b"x"}))
        self.put("jka.pk3", zip_of({"models/players/a/model.glm": b"x", "scripts/a.shader": b"x"}))
        self.put("doom.pk3", zip_of({"zscript.txt": b"x", "models/players/a.md3": b"x"}))
        self.put("pak0.pk3", zip_of({"maps/q3dm1.bsp": BSP3}))
        self.put("pak2.pk3", zip_of({"vm/ui.qvm": b"from somewhere else"}))
        self.put("pak3.pk3", zip_of({"vm/ui.qvm": b"x"})[:-9])
        self.scan()
        self.assertEqual([(i.port.id, i.state) for i in self.items], [("jkxr", "problem")] + [("quake3quest", "problem")] * 3 + [("questzdoom", "new")])
        self.assertEqual(sorted(self.unknown), ["rtcw.pk3"])

    def jedi_games(self):
        both = {"JK2": ("Jedi Outcast/GameData/base", {"maps/kejim_post.bsp": BSPJ, "maps/yavin1.bsp": BSPJ}, {"strip/a.sp": b"x"}),
                "JK3": ("academy/base", {"maps/yavin1.bsp": BSPJ, "maps/academy1.bsp": BSPJ}, {"ext_data/sabers/a.sab": b"x"})}
        for folder, zero, one in both.values():
            self.put(f"{folder}/ASSETS0.PK3", zip_of(zero))
            self.put(f"{folder}/assets1.pk3", zip_of(one))

    def test_jedi_games_and_their_addons(self):
        self.jedi_games()
        self.put("academy/base/zz_vr.txt", b"x")
        self.put("academy/base/blades.pk3", zip_of({"gfx/a.tga": b"x"}))
        self.put("skin.pk3", zip_of({"models/players/a/model.glm": b"x", "ext_data/npcs/a.npc": b"x"}))
        self.put("Outcast/zzKylebounty.pk3", zip_of({"models/players/kyle/model.glm": b"x"}))
        self.put("Outcast/z_vr_assets_base.pk3", zip_of({"ui/a.menu": b"x"}))
        self.bring_all()
        self.assertEqual(self.tree(self.jedi), ["JK2/base/assets0.pk3", "JK2/base/assets1.pk3", "JK2/base/zzKylebounty.pk3", "JK3/base/assets0.pk3",
                                                "JK3/base/assets1.pk3", "JK3/base/blades.pk3", "JK3/base/skin.pk3"])
        self.assertEqual([g["id"] for g in self.jedi.games if not g["missing"]], ["outcast", "academy"])
        self.assertEqual(check_game(self.jedi, self.jedi.game("outcast"))[0], "ok")
        self.assertIn("Bounty Hunter Kyle (Jedi Outcast)", [e["title"] for e in installed(self.jedi)])
        self.put("JK2/base/assets0.pk3", (self.jedi.data / "JK3/base/assets0.pk3").read_bytes(), self.jedi.data)
        self.assertEqual(check_game(self.jedi, self.jedi.game("outcast")), ("bad", "assets0.pk3: This is the file of Jedi Academy"))

    @unittest.skipIf(os.name == "nt", "Windows has no such permissions")
    def test_imported_files_are_only_for_the_player(self):
        self.put("Mine/progs.dat", b"code")
        self.put("Mine/maps/a.bsp", BSP)
        self.bring_all()
        modes = {p.name: p.stat().st_mode & 0o777 for p in (self.quake.data / "Mine").rglob("*")}
        self.assertEqual(modes, {"progs.dat": 0o640, "maps": 0o750, "a.bsp": 0o640})

    def test_jedi_mods(self):
        self.jedi_games()
        self.bring_all()
        nested = "JK2/nemesisofkatarn/nemesisofkatarn"
        self.put(f"{nested}/nemesisofkatarn.pk3", zip_of({"maps/bespinlevel1.bsp": BSPJ}), self.jedi.data)
        self.put(f"{nested}/saves/a.sav", b"save", self.jedi.data)
        self.put("nemesisofkatarn/extra.pk3", zip_of({"models/a.md3": b"x"}))
        self.put("ladder.zip", zip_of({"TheLadder/l.pk3": zip_of({"maps/ladder.bsp": BSPJ}), "TheLadder/readme.txt": b"hi"}))
        self.put("Jedi Academy/Mine/m.pk3", zip_of({"maps/m.bsp": BSPJ}))
        self.put("nobody/n.pk3", zip_of({"maps/n.bsp": BSPJ}))
        self.scan()
        self.assertEqual([i.title for i in self.items if i.state == "problem"], ["nobody"])
        for i in self.items:
            if i.state != "problem":
                self.drop.bring(i, self.ports)
        self.assertTrue({f"{nested}/extra.pk3", "JK2/TheLadder/l.pk3", "JK2/TheLadder/readme.txt", "JK3/Mine/m.pk3"} <= set(self.tree(self.jedi)))
        entry = next(e for e in installed(self.jedi) if e["title"] == "Mod: Nemesis of Katarn")
        self.assertEqual(entry["games"], ["Nemesis of Katarn"])
        remove(self.jedi, entry["id"])
        self.assertEqual([f for f in self.tree(self.jedi) if "nemesis" in f], [f"{nested}/saves/a.sav"])
        remove(self.jedi, next(e["id"] for e in installed(self.jedi) if e["title"] == "Jedi Outcast"))
        self.assertTrue((self.jedi.data / "JK2/base").is_dir())

    def half_life(self, top="Half-Life/"):
        self.put(f"{top}valve/liblist.gam", b'game "Half-Life"\r\nstartmap "c0a0"\r\ngamedll "dlls\\hl.dll"\r\n')
        for n in ("c0a0", "c5a1"):
            self.put(f"{top}valve/maps/{n}.bsp", BSPH)
        self.put(f"{top}valve/halflife.wad", WAD3)

    def test_half_life_and_its_expansions(self):
        self.half_life()
        for n in ("hl.exe", "valve/cl_dlls/client.dll", "valve/dlls/hl.so", "valve/config.cfg", "valve/SAVE/a.sav", "valve/media/StartupVids.txt"):
            self.put("Half-Life/" + n, b"pc")
        self.put("Half-Life/valve/violence.cfg", b"")
        self.put("Half-Life/valve/sound/a.wav", b"RIFF")
        for folder, name, maps in (("bshift", "Blue Shift", ("ba_tram1", "ba_outro")), ("gearbox", "Opposing Force", ("of0a0", "of7a0"))):
            self.put(f"Half-Life/{folder}/liblist.gam", f'game "{name}"\ngamedll "dlls\\own.dll"\n'.encode())
            for m in maps:
                self.put(f"Half-Life/{folder}/maps/{m}.bsp", BSPH)
        self.bring_all()
        self.assertEqual({i.title: i.state for i in self.items}, {"Half-Life": "new", "Blue Shift": "new", "Opposing Force": "new"})
        self.assertEqual(self.tree(self.half), sorted(["valve/liblist.gam", "valve/maps/c0a0.bsp", "valve/maps/c5a1.bsp", "valve/halflife.wad",
            "valve/violence.cfg", "valve/sound/a.wav", "bshift/liblist.gam", "bshift/maps/ba_tram1.bsp", "bshift/maps/ba_outro.bsp",
            "gearbox/liblist.gam", "gearbox/maps/of0a0.bsp", "gearbox/maps/of7a0.bsp"]))
        self.assertEqual(self.left(), sorted("Half-Life/" + n for n in ("hl.exe", "valve/cl_dlls/client.dll", "valve/dlls/hl.so", "valve/config.cfg",
                                                                        "valve/SAVE/a.sav", "valve/media/StartupVids.txt")))
        self.assertEqual([g["title"] for g in self.half.games if g["missing"]], [])
        state, text = check_game(self.half, self.half.game("halflife"))
        self.assertEqual(state, "ok")
        self.assertIn("5 files", text)

    def test_half_life_from_an_old_disc_with_another_folder_name(self):
        self.put("old.zip", zip_of({"My games/pak0.pak": pak_of({"maps/c0a0.bsp": BSPH}), "My games/liblist.gam": b'game "Half-Life"'}))
        self.bring_all()
        self.assertEqual(self.tree(self.half), ["valve/liblist.gam", "valve/pak0.pak"])
        self.assertEqual(self.half.game("halflife")["missing"], [])
        self.assertEqual(self.left(), ["Imported/old.zip"])

    def test_half_life_mods(self):
        self.put("my mod 1.0/liblist.gam", b'game "My Mod"\ngamedll "dlls\\hl.dll"')
        self.put("my mod 1.0/maps/c0a0.bsp", BSPH)  # its own version of a map of Half-Life
        self.put("hunger/liblist.gam", b'game "They Hunger"\ngamedll "dlls\\einar.dll"')
        self.put("hunger/maps/th_ep1_00.bsp", BSPH)
        self.put("cstrike/liblist.gam", b'game "Counter-Strike"\ngamedll "dlls\\mp.dll"')
        self.put("cstrike/maps/de_dust.bsp", BSPH)
        self.scan()
        self.assertEqual({i.title: i.state for i in self.items}, {"Half-Life mod: My Mod": "new", "Half-Life mod: They Hunger": "new",
                                                                  "Half-Life mod: Counter-Strike": "problem"})
        for i in self.items:
            if i.state == "new":
                self.drop.bring(i, self.ports)
        self.assertEqual(self.tree(self.half), ["Hunger/liblist.gam", "Hunger/maps/th_ep1_00.bsp", "my_mod_1_0/liblist.gam", "my_mod_1_0/maps/c0a0.bsp"])
        self.assertEqual({g["title"] for g in self.half.games if g["group"] == "found"}, {"My Mod", "They Hunger"})

    def test_removing_half_life_keeps_what_is_yours(self):
        self.half_life("")
        self.bring_all()
        for n in ("valve/save/a.sav", "valve/config.cfg", "bshift/save/b.sav", "bshift/liblist.gam", "bshift/maps/ba_tram1.bsp", "bshift/maps/ba_outro.bsp"):
            self.put(n, b"x", self.half.data)
        e = {e["title"]: e for e in installed(self.half)}
        self.assertEqual(e["Half-Life"]["games"], ["Half-Life", "Blue Shift"])
        self.assertEqual((e["Half-Life"]["state"], e["Blue Shift"]["state"]), ("ok", "bad"), "those maps aren't real ones")
        remove(self.half, e["Half-Life"]["id"])
        self.assertEqual([f for f in self.tree(self.half) if f.startswith("valve")], ["valve/config.cfg", "valve/save/a.sav"])
        self.assertIn("bshift/save/b.sav", self.tree(self.half))

    def test_damaged_half_life_files(self):
        for name, content in (("a.bsp", b"\x1e\0\0\0" + struct.pack("<ii", 100, 999) + bytes(112)), ("b.bsp", BSP), ("c.wad", b"WAD3" + struct.pack("<ii", 9, 12)),
                              ("d.pak", b"nope" * 9)):
            self.put("valve/" + name, content, self.half.data)
            self.assertEqual(check_file(self.half, "valve/" + name)[0], "bad", name)
        self.put("valve/pak0.pak", b"PACK" + struct.pack("<ii", 999, 64))
        self.put("valve/liblist.gam", b'game "Half-Life"')
        self.scan()
        self.assertEqual([i.state for i in self.items if i.port is self.half], ["problem"])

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

    def test_quake3_files(self):
        paks = Recognize.quake3_paks(self)
        for i, p in enumerate(paks):
            self.put(f"baseq3/pak{i}.pk3", p, self.quake3.data)
        self.put("baseq3/pakQ3Q.pk3", zip_of({"glsl/a": b"x"}), self.quake3.data)
        self.put("baseq3/two.PK3", zip_of({"maps/a.bsp": BSP3, "maps/b.bsp": BSP3}), self.quake3.data)
        self.put("baseq3/cut.pk3", zip_of({"maps/a.bsp": BSP3})[:-9], self.quake3.data)
        self.put("pack/lvl.pk3", zip_of({"scripts/arenas.txt": b"x"}), self.quake3.data)
        self.put("pack/q3config.cfg", b"mine", self.quake3.data)
        self.put("pack/description.txt", b"The pack", self.quake3.data)
        self.assertEqual(check_game(self.quake3, self.quake3.game("quake3"))[0], "ok")
        e = {e["title"]: e for e in installed(self.quake3)}
        self.assertEqual(sorted(e), ["Mod: The pack", "Quake III Arena", "cut.pk3", "two.PK3"])
        self.assertEqual((e["two.PK3"]["text"], e["cut.pk3"]["state"], e["Mod: The pack"]["games"]), ("2 maps", "bad", ["The pack"]))
        remove(self.quake3, e["Mod: The pack"]["id"])
        self.assertEqual([f for f in self.tree(self.quake3) if f.startswith("pack")], ["pack/q3config.cfg"])
        with open(self.quake3.data / "baseq3/pak0.pk3", "wb") as f:
            f.write(paks[0] + b" ")
        self.assertEqual(check_file(self.quake3, "baseq3/pak0.pk3")[0], "note")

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
