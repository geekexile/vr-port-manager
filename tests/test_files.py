"""Recognizing, importing, checking and removing data files, with small made-up files in the real formats."""
import io
import os
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from portmanager import files  # noqa: E402
from portmanager.files import DropFolder, Source, check_file, check_game, installed, remove  # noqa: E402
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
BSP2 = b"IBSP\x26\0\0\0map"
Q2PAK0 = pak_of({"maps/base1.bsp": BSP2, "maps/base2.bsp": BSP2})

BSPW = b"IBSP\x2f\0\0\0map"
WOLF_DEMO = zip_of({"maps/cutscene1.bsp": BSPW, "maps/escape1.bsp": BSPW, "maps/escape1.ai": b"x", "scripts/a.shader": b"x"})
WOLF = zip_of({"maps/cutscene1.bsp": BSPW, "maps/escape1.bsp": BSPW, "maps/escape2.bsp": BSPW, "maps/escape1.ai": b"x"})


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.drop = DropFolder(self.home / "drop", settle=0)
        self.drop.path.mkdir()
        self.doom, self.quake, self.raze, self.quake3, self.jedi, self.half, self.doom3, self.quake2, self.rtcw, self.prey = self.ports = [
            Port.load(ROOT / f"ports/{i}.json", data=self.home / i) for i in ("questzdoom", "quakequest", "razexr", "quake3quest", "jkxr", "lambda1vr",
                                                               "doom3quest", "quake2quest", "rtcwquest", "preyvr")]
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
        self.scan()
        for i in self.items:  # not by title: the files of one game share it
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
        self.put("heretic2/pak1.pak", pak_of({"maps/ssdocks.bsp": b"IBSP"}))
        self.put("unknown/pak0.pak", pak_of({"maps/dm1.bsp": BSPH}))
        self.put("gfx.wad", b"WAD2" + bytes(20))
        self.put("letter.pdf", b"%PDF")
        self.scan()
        self.assertEqual([i.state for i in self.items], ["problem", "problem"])
        self.assertIn("re-release", self.items[0].problem)
        self.assertEqual(sorted(self.unknown), ["gfx.wad", "heretic2/pak1.pak", "letter.pdf", "unknown/pak0.pak"])
        with self.assertRaises(PortError):
            self.drop.bring(self.items[0], self.ports)

    def test_doom_mods_as_moddb_packs_them(self):
        pk3, text = zip_of({"decorate.txt": b"actor A {}", "sprites/a.png": b"x"}), {"README.txt": b"hi"}
        self.put("nashgore.zip", zip_of({"nashgore_lzd.pk3": pk3}))
        self.put("ChexPatch.zip", zip_of({"cheques-07082020.pk3": pk3, "Old Version/cheques-old.pk3": pk3, **text}))
        self.put("ashes.zip", zip_of({f: pk3 for f in ("AshesSAMenu.pk3", "AshesAfterglow1_16.pk3", "Ashes2063EnrichedFDPatch.pk3",
                                                       "Ashes2063Enriched2_23.pk3", "Resources/gzdoom.pk3")} | text))
        self.put("pirates.zip", zip_of({"Pirates!.wad": wad(b"PWAD", "MAP01"), "credits!.txt": b"hi",
                                         "GAMEINFO.txt": b'iwad = doom2\nstartuptitle = "Pirate Doom!"'}))
        self.bring_all()
        got = {f for f in self.tree(self.doom)}
        for f in ("nashgore_lzd.pk3", "cheques-07082020.pk3", "AshesSAMenu.pk3", "AshesAfterglow1_16.pk3", "Ashes2063EnrichedFDPatch.pk3",
                  "Ashes2063Enriched2_23.pk3", "Pirates!.wad"):
            self.assertIn("mods/" + f, got)
        self.assertEqual(len(got), 7, "no files of PC engines and no old versions")
        self.assertEqual(self.tree(self.half), [], "a Doom gameinfo.txt isn't a Half-Life mod")
        self.doom.rescan()
        self.assertEqual(self.doom.game("ashes1")["missing"], ["wads/freedoom2.wad"])

    def test_big_files_in_a_zip_are_unpacked_once(self):
        noise = os.urandom(3 << 20)
        inner = zip_of({"decorate.txt": b"x", "a.lmp": noise, "maps/z.wad": b"y"})
        self.put("big.zip", zip_of({"big.pk3": inner}))
        source = Source("big.pk3", len(inner), self.drop.path / "big.zip", "big.pk3")
        for at, length in ((0, 32), (len(inner) - 50, 50), (len(inner) - (1 << 20) - 7, 100), (5, 2000), (len(inner), 1), (0, -1)):
            with source.open() as f:
                f.read(3)
                f.seek(at)
                self.assertEqual(f.read(length), inner[at:] if length < 0 else inner[at:at + length], (at, length))
        self.scan()
        with mock.patch("zipfile.ZipExtFile.seek", side_effect=AssertionError("unpacked again")):
            with source.open() as f, zipfile.ZipFile(f) as z:
                self.assertEqual(len(z.namelist()), 3)
        self.put("other.zip", zip_of({"other.pk3": inner[:-1] + b"x", "a.pk3": inner}))
        self.scan()
        opened, real = [], self.drop._open_zip
        with mock.patch.object(self.drop, "_open_zip", side_effect=lambda s, ports: opened.append(s.name) or real(s, ports)):
            self.drop.bring(next(i for i in self.items if i.archive.name == "big.zip"), self.ports)
        self.assertEqual(opened, ["big.zip"], "the other zips aren't looked at again")
        self.assertEqual((self.doom.data / "mods/big.pk3").read_bytes(), inner)
        self.assertIn("Imported/big.zip", self.left())
        (self.drop.path / "other.zip").unlink()
        self.scan()
        self.assertEqual(files._tails, {}, "forgotten once the zip is gone")

    def test_a_zip_with_something_you_already_have(self):
        freedoom = wad(b"IWAD", "MAP01")
        self.put("wads/freedoom2.wad", freedoom, self.doom.data)
        self.put("ashes.zip", zip_of({"A/AshesSAMenu.pk3": zip_of({"decorate.txt": b"x"}), "A/freedoom2.wad": freedoom}))
        self.scan()
        self.assertEqual([i.state for i in self.items], ["new", "have"])
        for i in self.items:  # as "Import all" does
            self.drop.bring(i, self.ports)
        self.assertEqual(self.left(), ["Imported/ashes.zip"])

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

    def doom_3(self, top="Doom 3/", base=None):
        for i in range(9):
            self.put(f"{top}base/pak00{i}.pk4", zip_of({"maps/game/mars_city1.map" if not i else f"script/{i}.script": b"x"}), base)
        self.put(f"{top}d3xp/pak000.pk4", zip_of({"maps/game/erebus1.map": b"x"}), base)
        self.put(f"{top}d3xp/pak001.pk4", zip_of({"efxs/a.efx": b"x"}), base)

    def test_doom_3_and_its_expansion(self):
        self.doom_3()
        for n in ("Doom3.exe", "base/gamex86.dll", "base/DoomConfig.cfg", "base/savegames/a.save", "base/pak399.pk4"):
            self.put("Doom 3/" + n, zip_of({"a": b"x"}))
        self.bring_all()
        self.assertEqual({i.title: i.state for i in self.items}, {"Doom 3": "new", "Resurrection of Evil": "new"})
        self.assertEqual(self.tree(self.doom3), sorted([f"base/pak00{i}.pk4" for i in range(9)] + ["d3xp/pak000.pk4", "d3xp/pak001.pk4"]))
        self.assertEqual(len(self.left()), 5)
        self.assertEqual([g["title"] for g in self.doom3.games if g["missing"]], ["The Lost Mission"])
        for g, n in (("doom3", "9 files"), ("evil", "2 files")):
            state, text = check_game(self.doom3, self.doom3.game(g))
            self.assertEqual(state, "ok")
            self.assertIn(n, text)

    def test_doom_3_games_are_told_apart_by_their_maps(self):
        self.put("one/pak000.pk4", zip_of({"maps/game/erebus1.map": b"x"}))
        self.put("Lost Mission.zip", zip_of({"d3le/lm_pak.pk4": zip_of({"maps/game/le_enpro1.map": b"x"}), "d3le/pak000.pk4": zip_of({"a": b"x"}),
                                              "languages/zpak000le_english.pk4": zip_of({"b": b"x"})}))
        self.bring_all()
        self.assertEqual(self.tree(self.doom3), ["d3le/lm_pak.pk4", "d3xp/pak000.pk4"])

    def test_not_for_doom3quest(self):
        self.put("DOOM 3 BFG Edition/base/_common.resources", b"x")
        self.put("Quake 4/q4base/pak001.pk4", zip_of({"maps/game/a.map": b"x"}))
        self.put("Prey/base/pak000.pk4", zip_of({"maps/game/roadhouse.map": b"x"}))
        self.put("coded/a.pk4", zip_of({"binary.conf": b"0", "gamex86.dll": b"x"}))
        self.put("loose.pk4", zip_of({"def/a.def": b"x"}))
        self.put("bad/base/pak001.pk4", zip_of({"a": b"x"})[:-9])
        self.scan()
        self.assertEqual([i.title for i in self.items if i.port is self.prey], ["Prey (2006)"])
        rest = [i for i in self.items if i.port is not self.prey]
        self.assertEqual({i.state for i in rest}, {"problem"})
        self.assertEqual({i.title for i in rest}, {"Doom 3 BFG Edition", "Doom 3 mod: coded", "Doom 3 mod: loose.pk4", "pak001.pk4"})
        self.assertEqual(sorted(self.unknown), ["Quake 4/q4base/pak001.pk4"])

    def test_doom_3_mods(self):
        self.put("My mod/a.pk4", zip_of({"def/a.def": b"x"}))
        self.put("My mod/description.txt", b"Mine")
        self.put("CDoom/pak400.pk4", zip_of({"binary.conf": b"0"}))
        self.bring_all()
        self.assertEqual(self.tree(self.doom3), ["My_mod/a.pk4", "My_mod/description.txt", "cdoom/pak400.pk4"])

    def test_removing_doom_3_keeps_what_is_yours(self):
        self.doom_3("", self.doom3.data)
        for n in ("base/pak399.pk4", "base/demo00.pk4", "base/quest3_default.cfg", "config/base/doom3quest.cfg", "saves_v1.3/base/savegames/a.save"):
            self.put(n, b"x", self.doom3.data)
        e = {e["title"]: e for e in installed(self.doom3)}
        self.assertEqual(sorted(e), ["Doom 3", "Resurrection of Evil"])
        self.assertEqual({x["state"] for x in e.values()}, {"ok"})
        self.assertEqual(e["Doom 3"]["games"], ["Doom 3", "Resurrection of Evil"])
        remove(self.doom3, e["Doom 3"]["id"])
        self.assertEqual([f for f in self.tree(self.doom3) if not f.startswith("d3xp")], ["base/demo00.pk4", "base/pak399.pk4",
                         "base/quest3_default.cfg", "config/base/doom3quest.cfg", "saves_v1.3/base/savegames/a.save"])
        self.put("base/pak000.pk4", zip_of({"maps/game/erebus1.map": b"x"}), self.doom3.data)
        self.assertEqual(check_file(self.doom3, "base/pak000.pk4")[0], "bad")

    def quake_2(self, top, base=None):
        self.put(top + "pak0.pak", Q2PAK0, base)
        self.put(top + "pak1.pak", pak_of({"maps/q2dm1.bsp": BSP2}), base)
        self.put(top + "video/idlog.cin", b"film", base)

    def test_quake_2_from_the_steam_folder(self):
        self.quake_2("Quake 2/baseq2/")
        for n in ("quake2.exe", "baseq2/gamex86.dll", "baseq2/config.cfg", "baseq2/save/current/a.sav", "baseq2/players/male/a.md2", "rogue/video/r.cin",
                  "rerelease/baseq2/video/idlog.cin"):
            self.put("Quake 2/" + n, b"x")
        self.put("Quake 2/rerelease/baseq2/pak0.pak", pak_of({"maps/base1.bsp": BSP2, "maps/badlands.bsp": BSP2, "mapdb.json": b"{}"}))
        for n in ("track02.ogg", "track21.ogg", "track64.ogg"):
            self.put("Quake 2/rerelease/baseq2/music/" + n, b"OggS")
        self.put("Quake 2/rogue/pak0.pak", pak_of({"maps/rmine1.bsp": BSP2}))
        self.put("Quake 2/xatrix/pak0.pak", pak_of({"maps/badlands.bsp": BSP2}))
        got = self.scan()
        self.assertEqual({t: i.state for t, i in got.items()}, {"Quake II": "new", "Quake II soundtrack": "new", "Quake II, 2023 remaster": "problem",
                                                               "Quake II: Ground Zero": "problem", "Quake II: The Reckoning": "problem"})
        self.assertEqual({i.port for i in self.items}, {self.quake2})
        self.assertEqual(len(self.items), 5)
        for t in ("Quake II", "Quake II soundtrack"):
            self.drop.bring(got[t], self.ports)
        self.assertEqual(self.tree(self.quake2), ["music/Track02.ogg", "music/Track21.ogg", "pak0.pak", "pak1.pak", "video/idlog.cin"])
        self.assertEqual(len(self.left()), 11, "everything else stays where it was")
        state, text = check_game(self.quake2, self.quake2.game("quake2"))
        self.assertEqual(state, "ok")
        self.assertIn("3 files", text)
        self.assertIn("The full game", text)

    def test_quake_2_pieces(self):
        self.put("Quake.zip", zip_of({"id1/music/track02.ogg": b"OggS"}))
        self.put("id1/music/track02.ogg", b"OggS")
        self.put("valve/pak6.pak", pak_of({"textures/a.wal": b"x"}))
        self.assertEqual(self.scan(), {}, "only a place of Quake II's own makes these its files")
        self.put("GOG/baseq2/pak0.pak", Q2PAK0)
        self.put("GOG/music/Track03.ogg", b"OggS")
        self.put("mine.zip", zip_of({"baseq2/PAK6.PAK": pak_of({"textures/a.wal": b"x"}), "baseq2/pak99.pak": pak_of({"a": b"x"})}))
        self.put("just/pak1.pak", pak_of({"maps/q2dm1.bsp": BSP2}))
        self.bring_all()
        self.assertEqual({i.title for i in self.items}, {"Quake II", "Quake II soundtrack", "Quake II add-on: PAK6.PAK", "Quake II, part of the files"})
        self.assertEqual(self.tree(self.quake2), ["music/Track03.ogg", "pak0.pak", "pak1.pak", "pak6.pak"])

    def test_not_for_quake2quest(self):
        self.put("demo/baseq2/pak0.pak", pak_of({"maps/demo1.bsp": BSP2}))
        self.put("cut/baseq2/pak0.pak", b"PACK" + struct.pack("<ii", 999, 64))
        self.put("ctf/pak0.pak", pak_of({"maps/q2ctf1.bsp": BSP2}))
        self.put("odd/baseq2/pak0.pak", pak_of({"a": b"x"}))
        self.scan()
        self.assertEqual([(i.port, i.state) for i in self.items], [(self.quake2, "problem")] * 4)
        self.assertEqual(self.unknown, [])

    def test_quake_2_replaces_the_demo(self):
        demo = pak_of({"maps/demo1.bsp": BSP2})
        self.put("pak0.pak", demo, self.quake2.data)
        self.assertEqual(check_game(self.quake2, self.quake2.game("quake2"))[0], "note")
        self.put("baseq2/pak0.pak", Q2PAK0)
        self.assertEqual(self.scan()["Quake II"].state, "replaces")
        self.bring_all()
        self.assertEqual((self.drop.path / "Replaced/Quake2Quest/pak0.pak").read_bytes(), demo)
        self.assertEqual(check_game(self.quake2, self.quake2.game("quake2"))[0], "ok")

    def test_removing_quake_2_keeps_what_is_yours(self):
        self.quake_2("", self.quake2.data)
        mine = ["autoexec.cfg", "commandline.txt", "config.cfg", "pak99.pak", "save/save0/game.ssv", "vignette.tga", "wheel/a.tga"]
        for n in (*mine, "music/Track02.ogg"):
            self.put(n, b"OggS", self.quake2.data)
        self.put("pak6.pak", pak_of({"textures/a.wal": b"x"}), self.quake2.data)
        e = {e["title"]: e for e in installed(self.quake2)}
        self.assertEqual({t: (x["state"], len(x["files"])) for t, x in e.items()},
                         {"Quake II": ("ok", 3), "Quake II soundtrack": ("ok", 1), "Add-on: pak6.pak": ("ok", 1)})
        self.assertEqual(e["Quake II"]["games"], ["Quake II"])
        remove(self.quake2, e["Quake II"]["id"])
        self.assertEqual(self.tree(self.quake2), sorted([*mine, "music/Track02.ogg", "pak6.pak"]))
        self.assertFalse((self.quake2.data / "video").exists())
        for content in (pak_of({"maps/base1.bsp": BSP2, "mapdb.json": b"{}"}), PAK0, b"nope" * 9):
            self.put("pak0.pak", content, self.quake2.data)
            self.assertEqual(check_file(self.quake2, "pak0.pak")[0], "bad")

    def wolf(self, top, base=None):
        self.put(top + "pak0.pk3", WOLF, base)
        for i in range(1, 5):
            self.put(f"{top}sp_pak{i}.pk3", zip_of({"text/a.txt": b"x", **({"maps/dam.bsp": BSPW, "maps/end.ai": b"x"} if i == 4 else {})}), base)

    def test_rtcw_from_the_steam_folder(self):
        top = "Return to Castle Wolfenstein/"
        self.wolf(top + "Main/")
        others = ["WolfSP.exe", "qagamex86.dll", "uix86.dll", "Main/autoexec.cfg", "Main/save/a.svg", "Main/qagame_mp_x86.dll"]
        for n in others:
            self.put(top + n, b"x")
        online = {"mp_bin": {"ui_mp_x86.dll": b"x"}, "mp_pak0": {"maps/mp_base.bsp": BSPW}, "mp_pak4": {"scripts/gfx.shader": b"x"},
                  "mp_pakmaps0": {"maps/mp_ice.bsp": BSPW, "gfx/2d/a.tga": b"x"}}
        for n, c in online.items():
            self.put(f"{top}Main/{n}.pk3", zip_of(c))
        got = self.scan()
        self.assertEqual({(i.port, t, i.state, len(i.moves)) for t, i in got.items()},
                         {(self.rtcw, "Return to Castle Wolfenstein", "new", 5), (self.rtcw, "Return to Castle Wolfenstein, multiplayer", "problem", 4)})
        self.assertEqual(len(self.items), 2)
        self.drop.bring(got["Return to Castle Wolfenstein"], self.ports)
        self.assertEqual(self.tree(self.rtcw), ["Main/pak0.pk3", *(f"Main/sp_pak{i}.pk3" for i in range(1, 5))])
        self.assertEqual(len(self.left()), len(others) + len(online), "everything else stays where it was")
        state, text = check_game(self.rtcw, self.rtcw.game("rtcw"))
        self.assertEqual(state, "ok")
        self.assertIn("5 files", text)
        self.assertIn("The full game", text)

    def test_rtcw_pieces_and_add_ons(self):
        level = zip_of({"maps/keep.bsp": BSPW, "maps/keep.ai": b"x", "scripts/keep.shader": b"x"})
        self.put("keep.zip", zip_of({"keep.pk3": level, "readme.txt": b"hi"}))
        self.put("RTCWQuest/Main/sp_pak2.pk3", zip_of({"gfx/a.tga": b"x"}))
        self.put("RTCWQuest/Main/HD.pk3", zip_of({"textures/a.tga": b"x"}))
        self.put("RTCWQuest/Main/z_vr_assets.pk3", zip_of({"gfx/2d/a.tga": b"x"}))
        self.put("conversion/new.pk3", level)
        self.put("conversion/qagamex86.dll", b"MZ")
        self.scan()
        self.assertEqual({i.title: i.state for i in self.items}, {
            "Return to Castle Wolfenstein, part of the files": "new", "Wolfenstein add-on: keep.pk3": "new", "Wolfenstein add-on: HD.pk3": "new",
            "RTCWQuest's own files": "problem", "Wolfenstein add-on: new.pk3": "problem"})
        for i in self.items:
            if i.state == "new":
                self.drop.bring(i, self.ports)
        self.assertEqual(self.tree(self.rtcw), ["Main/HD.pk3", "Main/keep.pk3", "Main/sp_pak2.pk3"])
        self.assertEqual(check_file(self.rtcw, "Main/keep.pk3"), ("ok", "Map: keep"))

    def test_not_for_rtcwquest(self):
        self.put("moh/main/pak0.pk3", zip_of({"maps/dm/mohdm1.bsp": b"2015\x13\0\0\0"}))
        self.put("et/etmain/pak0.pk3", zip_of({"maps/oasis.bsp": BSPW}))
        self.put("et/etmain/mp_bin.pk3", zip_of({"ui_mp_x86.dll": b"x"}))
        self.assertEqual(self.scan(), {})
        self.put("demo/Main/pak0.pk3", WOLF_DEMO)
        self.put("cut/Main/pak0.pk3", WOLF[:-9])
        self.put("cut/Main/sp_pak1.pk3", zip_of({"text/a.txt": b"x"})[:-9])
        self.put("odd/Main/pak0.pk3", zip_of({"maps/q3dm1.bsp": BSP3}))
        self.put("odd/Main/sp_pak3.pk3", zip_of({"text/a.txt": b"x"}))
        self.scan()
        self.assertEqual(sorted((i.port.id, i.state) for i in self.items), [("rtcwquest", "new")] + [("rtcwquest", "problem")] * 4)

    def test_rtcw_replaces_the_demo(self):
        self.put("Main/pak0.pk3", WOLF_DEMO, self.rtcw.data)
        self.rtcw.spec["demo_size"] = len(WOLF_DEMO)
        self.rtcw.rescan()
        self.assertEqual(check_game(self.rtcw, self.rtcw.game("rtcw"))[0], "note")
        self.wolf("Main/")
        self.assertEqual(self.scan()["Return to Castle Wolfenstein"].state, "replaces")
        self.bring_all()
        self.assertEqual((self.drop.path / "Replaced/RTCWQuest/Main/pak0.pk3").read_bytes(), WOLF_DEMO)
        self.assertEqual(check_game(self.rtcw, self.rtcw.game("rtcw"))[0], "ok")

    def test_removing_rtcw_keeps_what_is_yours(self):
        self.wolf("Main/", self.rtcw.data)
        mine = ["Main/save/autosave/escape1.svg", "Main/save/mine.svg", "Main/sp_vpak8.pk3", "Main/wolfconfig.cfg", "Main/z_vr_assets.pk3",
                "Main/z_zvr_weapons.pk3", "commandline.txt"]
        for n in mine:
            self.put(n, b"x", self.rtcw.data)
        self.put("Main/HD.pk3", zip_of({"textures/a.tga": b"x"}), self.rtcw.data)
        e = {e["title"]: e for e in installed(self.rtcw)}
        self.assertEqual({t: (x["state"], len(x["files"])) for t, x in e.items()}, {"Return to Castle Wolfenstein": ("ok", 5), "Add-on: HD.pk3": ("ok", 1)})
        self.assertEqual(e["Return to Castle Wolfenstein"]["games"], ["Return to Castle Wolfenstein"])
        remove(self.rtcw, e["Return to Castle Wolfenstein"]["id"])
        self.assertEqual(self.tree(self.rtcw), sorted([*mine, "Main/HD.pk3"]))
        for content in (zip_of({"maps/q3dm1.bsp": BSP3}), WOLF[:-9]):
            self.put("Main/pak0.pk3", content, self.rtcw.data)
            self.assertEqual(check_file(self.rtcw, "Main/pak0.pk3")[0], "bad")

    def prey_paks(self, top, base=None):
        for i in range(5):
            self.put(f"{top}pak00{i}.pk4", zip_of({"maps/game/roadhouse.map" if not i else f"dds/{i}.dds": b"x"}), base)
        self.put(top + "game00.pk4", zip_of({"binary.conf": b"0", "gamex86.dll": b"MZ"}), base)

    def test_prey_from_the_steam_folder(self):
        self.prey_paks("Prey/base/")
        for n in ("prey.exe", "base/preyconfig.cfg", "base/savegames/a.save"):
            self.put("Prey/" + n, b"x")
        self.assertEqual({(i.port, t, i.state, len(i.moves)) for t, i in self.scan().items()}, {(self.prey, "Prey (2006)", "new", 6)})
        self.bring_all()
        self.assertEqual(self.tree(self.prey), ["preybase/game00.pk4", *(f"preybase/pak00{i}.pk4" for i in range(5))])
        self.assertEqual(self.tree(self.doom3), [])
        self.assertEqual(len(self.left()), 3)
        state, text = check_game(self.prey, self.prey.game("prey"))
        self.assertEqual(state, "ok")
        self.assertIn("6 files", text)
        self.assertIn("The full game", text)

    def test_prey_zipped_and_from_a_quest(self):
        self.put("Prey.zip", zip_of({f"pak00{i}.pk4": zip_of({"maps/game/roadhouse.map" if not i else "a": b"x"}) for i in range(5)}))
        self.put("PreyVR/preybase/HD.pk4", zip_of({"textures/a.tga": b"x"}))
        self.put("PreyVR/preybase/lostcity.pk4", zip_of({"maps/bja_sp/lostcity.map": b"x"}))
        self.put("PreyVR/preybase/DemoBackup/demo00.pk4", zip_of({"maps/game/feedingtowera.map": b"x"}))
        self.put("PreyVR/preybase/cut.pk4", zip_of({"a": b"x"})[:-9])
        self.put("PreyVR/preybase/pak000.pk4", zip_of({"maps/game/mars_city1.map": b"x"}))
        self.scan()
        self.assertEqual(sorted((i.port.id, i.title, i.state) for i in self.items), sorted([
            ("preyvr", "Prey (2006)", "new"), ("preyvr", "Prey add-on: HD.pk4", "new"), ("preyvr", "PreyVR's own files", "problem"),
            ("preyvr", "PreyVR's own files", "problem"), ("preyvr", "cut.pk4", "problem"), ("preyvr", "PreyVR/preybase/pak000.pk4", "problem")]))

    def test_doom_3_isnt_taken_for_prey(self):
        self.put("Doom 3/base/pak000.pk4", zip_of({"maps/game/mars_city1.map": b"x"}))
        self.put("Doom 3/base/pak001.pk4", zip_of({"a": b"x"}))
        self.scan()
        self.assertEqual({i.port for i in self.items}, {self.doom3})

    def test_removing_prey_keeps_what_is_yours(self):
        self.prey_paks("preybase/", self.prey.data)
        mine = ["preybase/DemoBackup/demo00.pk4", "preybase/lostcity.pk4", "preybase/vr_support.pk4", "preybase/zPREY_SKY123.pk4",
                "saves/preybase/preyconfig.cfg", "saves/preybase/savegames/a.save"]
        for n in mine:
            self.put(n, b"x", self.prey.data)
        self.put("preybase/HD.pk4", zip_of({"textures/a.tga": b"x"}), self.prey.data)
        e = {e["title"]: e for e in installed(self.prey)}
        self.assertEqual({t: (x["state"], len(x["files"])) for t, x in e.items()}, {"Prey (2006)": ("ok", 6), "Add-on: HD.pk4": ("ok", 1)})
        self.assertEqual(e["Prey (2006)"]["games"], ["Prey (2006)"])
        remove(self.prey, e["Prey (2006)"]["id"])
        self.assertEqual(self.tree(self.prey), sorted([*mine, "preybase/HD.pk4"]))
        self.put("preybase/demo00.pk4", zip_of({"maps/game/feedingtowera.map": b"x"}), self.prey.data)
        self.assertEqual(check_game(self.prey, self.prey.game("prey"))[0], "note")
        self.put("preybase/pak000.pk4", zip_of({"maps/game/mars_city1.map": b"x"}), self.prey.data)
        self.assertEqual(check_file(self.prey, "preybase/pak000.pk4")[0], "bad")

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
