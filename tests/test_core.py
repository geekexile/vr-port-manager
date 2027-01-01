"""Runs anywhere with plain Python: python -m unittest discover -s tests"""
import json
import shutil
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from portmanager import files, steam  # noqa: E402
from portmanager.port import DoomPort, Port, PortError, State, quote  # noqa: E402

SPEC = json.loads((ROOT / "ports/questzdoom.json").read_text(encoding="utf-8"))
PRESETS = ROOT / "tests/presets"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.data = self.home / "Applications/quest-frame/com.drbeef.questzdoom/lepton-data/external/QuestZDoom"
        for g in SPEC["games"]:
            for f in [g["iwad"], *g["files"], *g["mods"]]:
                self.add(f)
        for m in SPEC["mods"]:
            self.add(m["file"])
        self.port = DoomPort(SPEC, home=self.home)
        self.state = State(self.home / "state.json")

    def add(self, name, content=b"PWAD"):
        p = self.data / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)

    def command(self, game_id):
        g = self.port.game(game_id)
        return self.port.command(g, self.state.settings(self.port, g))


class Commands(Base):
    def test_defaults_equal_the_presets(self):
        presets = sorted(PRESETS.glob("*.txt"))
        self.assertEqual(len(presets), 33)
        for p in presets:
            with self.subTest(p.stem):
                expected = p.read_text().strip()
                if p.stem in ("tnt", "plutonia"):  # Voxel Doom isn't made for these two
                    expected = expected.replace("mods/cheello_voxels_v2_1_lzd.pk3 ", "")
                self.assertEqual(self.command(p.stem), expected)

    def test_catalogue_is_consistent(self):
        ids = [g["id"] for g in SPEC["games"]]
        self.assertEqual(len(ids), len(set(ids)))
        known = {m["file"] for m in SPEC["mods"]}
        groups = {g["id"] for g in SPEC["groups"]}
        for g in SPEC["games"]:
            self.assertLessEqual(set(g["mods"]), known)
            self.assertIn(g["group"], groups)

    def test_deathkings_finds_hexen(self):
        command = self.command("deathkings")
        self.assertIn("-iwad wads/HEXDD.WAD -file mods/laser", command)
        self.assertNotIn("HEXEN.WAD", command)
        self.port.activate(self.command("doom2"))
        self.assertFalse((self.data / "hexen.wad").exists())
        for _ in range(2):
            self.port.activate(command)
            self.assertTrue((self.data / "hexen.wad").samefile(self.data / "wads/HEXEN.WAD"))
        entry = next(e for e in files.installed(self.port) if e["id"] == "wads/HEXEN.WAD")
        self.assertEqual(entry["games"], ["Hexen", "Hexen: Deathkings of the Dark Citadel"])
        files.remove(self.port, entry["id"])
        self.assertFalse((self.data / "hexen.wad").exists(), "the space is really free")
        with self.assertRaisesRegex(PortError, "HEXEN.WAD"):
            self.command("deathkings")

    def test_a_hexen_of_your_own_is_left_alone(self):
        self.add("Hexen.wad", b"mine")
        self.port.activate(self.command("deathkings"))
        files.remove(self.port, "wads/HEXEN.WAD")
        self.assertEqual((self.data / "Hexen.wad").read_bytes(), b"mine")

    def test_file_names_match_in_any_case(self):
        (self.data / "wads/DOOM2.WAD").rename(self.data / "wads/doom2x")
        (self.data / "wads/doom2x").rename(self.data / "wads/Doom2.wad")
        self.port.rescan()
        self.assertIn("-iwad wads/Doom2.wad ", self.command("doom2"))

    def test_missing_base_game_is_refused_and_missing_mod_skipped(self):
        (self.data / "wads/HEXEN.WAD").unlink()
        (self.data / "mods/WeaponsForVR.pk3").unlink()
        self.port.rescan()
        with self.assertRaisesRegex(PortError, "HEXEN.WAD"):
            self.command("hexen")
        self.assertNotIn("WeaponsForVR", self.command("doom"))

    def test_unknown_files(self):
        self.add("wads/MyGame.wad", b"IWAD")
        self.add("wads/justmaps.wad", b"PWAD")
        self.add("mods/My mod.pk3")
        self.port.rescan()
        found = [g["title"] for g in self.port.games if g["group"] == "found"]
        self.assertEqual(found, ["MyGame"])
        doom = self.port.game("doom")
        self.assertIn("mods/My mod.pk3", [m["file"] for m in self.port.mods_for(doom)])
        self.state.change(self.port, doom, mods=["mods/laser-sight-0.5.5-vr.pk3", "mods/My mod.pk3"])
        self.assertIn('-file "mods/My mod.pk3" mods/laser-sight-0.5.5-vr.pk3 +logfile', self.command("doom"))

    def toggle(self, game_id, *names):
        g = self.port.game(game_id)
        mods = g["mods"]
        for n in names:
            mods = self.port.toggled(g, mods, "mods/" + n)
        return {m.split("/")[1] for m in mods}

    def test_brutal_doom_brings_its_weapons_and_replaces_what_clashes(self):
        on = self.toggle("scythe2", "brutalv21.pk3")
        self.assertEqual(on, {"brutalv21.pk3", "BR_VR_Quest_RC2.zip", "laser-sight-0.5.5-vr.pk3", "Ultimate-Cheat-Menu.zip"})
        on = self.toggle("scythe2", "BR_TactiCool_Replacer.zip")
        self.assertLessEqual({"brutalv21.pk3", "BR_VR_Quest_RC2.zip", "BR_TactiCool_Replacer.zip"}, on)
        on = self.toggle("scythe2", "BR_TactiCool_Replacer.zip", "brutalv21.pk3")
        self.assertFalse({"brutalv21.pk3", "BR_VR_Quest_RC2.zip", "BR_TactiCool_Replacer.zip"} & on)
        on = self.toggle("scythe2", "brutalv21.pk3", "WeaponsForVR.pk3")
        self.assertFalse({"brutalv21.pk3", "BR_VR_Quest_RC2.zip"} & on)
        on = self.toggle("scythe2", "brutalv21.pk3", "meatgrinderV2C.pk3")
        self.assertIn("BR_VR_MeatGrinder.zip", on)
        self.assertFalse({"brutalv21.pk3", "BR_VR_Quest_RC2.zip"} & on)

    def test_no_choice_leads_to_a_clash(self):
        """Every mod switched on after every other one, in every game."""
        for g in self.port.games:
            offered = [m["file"] for m in self.port.mods_for(g)]
            starts = [self.port.usable(g, g["mods"])] + [self.port.toggled(g, [], a) for a in offered]
            for mods in starts + [self.port.toggled(g, s, b) for s in starts for b in offered if b not in s]:
                known = [self.port._known(f) for f in [*g["files"], *mods]]
                clashes = [(a["title"], b["title"]) for a in known for b in known if "title" in a and "title" in b and self.port.clash(a, b)]
                self.assertEqual(clashes, [], g["id"])
                self.assertEqual(self.port.usable(g, mods), mods)

    def test_a_clash_saved_earlier_does_not_reach_the_engine(self):
        """Both define bd_bloodamount, and the engine quits on that. The one chosen last stays."""
        gore, brutal = "mods/sm4BBgorev3.pk3", "mods/brutalv21.pk3"
        for mods, stays, goes in (([gore, brutal], brutal, gore), ([brutal, gore], gore, brutal)):
            self.state.change(self.port, self.port.game("chex3"), mods=mods)
            self.assertIn(stays, self.command("chex3"))
            self.assertNotIn(goes, self.command("chex3"))

    def test_mods_that_do_not_fit_stay_out(self):
        voxels = "mods/cheello_voxels_v2_1_lzd.pk3"
        for game, fits in {"doom": True, "freedoom2": True, "tnt": False, "plutonia": False, "brutal": False, "heretic": False}.items():
            g = self.port.game(game)
            self.assertEqual(voxels in [m["file"] for m in self.port.mods_for(g)], fits, game)
            self.state.change(self.port, g, mods=[voxels])  # chosen before the rules were known
            self.assertEqual("cheello" in self.command(game), fits, game)
        g = self.port.game("doom2")
        self.state.change(self.port, g, mods=["mods/BR_VR_Quest_RC2.zip"])
        self.assertNotIn("BR_VR", self.command("doom2"), "weapons without the mod they belong to")

    def test_base_game_lists_what_starts_from_it(self):
        titles = {i: [g["id"] for g in self.port.add_ons(self.port.game(i))] for i in ("doom", "doom2", "freedoom2", "heretic", "scythe2")}
        self.assertEqual(titles["doom"], ["sigil", "sigil2", "mapsofchaos1", "dtwid"])
        self.assertIn("goingdown", titles["doom2"])
        self.assertEqual(titles["freedoom2"], ["ashes1", "ashes2", "ashes3"])
        self.assertEqual(titles["heretic"] + titles["scythe2"], [])
        (self.data / "mods/gd.wad").unlink()
        self.port.rescan()
        self.assertNotIn("goingdown", [g["id"] for g in self.port.add_ons(self.port.game("doom2"))])

    def test_rules_name_things_that_exist(self):
        files_ = {m["file"] for m in SPEC["mods"]}
        groups = {m.get("only_one") for m in SPEC["mods"]}
        game_files = {f for g in SPEC["games"] for f in g["files"]}
        places = {"any"} | {g[k] for g in SPEC["games"] for k in ("id", "family", "iwad")}
        for m in SPEC["mods"]:
            self.assertLessEqual(set(m["for"]) | set(m.get("not", [])), places, m["title"])
            self.assertLessEqual(set(m.get("clashes", [])), files_ | groups | game_files, m["title"])
            self.assertLessEqual({m.get("needs", m["file"]), *m.get("brings", [])}, files_, m["title"])

    def test_game_files_are_not_offered_as_mods(self):
        offered = {m["file"] for m in self.port.mods_for(self.port.game("doom2"))}
        self.assertNotIn("mods/AV.WAD", offered)
        self.assertNotIn("mods/hexen_gz_v4.pk3", offered)

    def test_quote_and_argument_limit(self):
        self.assertEqual(quote("a b"), '"a b"')
        with self.assertRaises(PortError):
            quote('a"b')
        many = [f"mods/x{i}.wad" for i in range(300)]
        for m in many:
            self.add(m)
        self.port.rescan()
        self.state.change(self.port, self.port.game("doom"), mods=many)
        with self.assertRaisesRegex(PortError, "more mods"):
            self.command("doom")


class Quake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "QuakeQuest"
        self.state = State(Path(tmp.name) / "state.json")
        self.add("id1/pak0.pak", "id1/PAK1.PAK", "id1/config.cfg")
        self.port = Port.load(ROOT / "ports/quakequest.json", data=self.data)

    def add(self, *names):
        for n in names:
            (self.data / n).parent.mkdir(parents=True, exist_ok=True)
            (self.data / n).write_bytes(b"PACK")

    def command(self, game_id, **choices):
        g = self.port.game(game_id)
        if choices:
            self.state.change(self.port, g, **choices)
        return self.port.command(g, self.state.settings(self.port, g))

    def test_untouched_quake_is_the_stock_command(self):
        self.assertEqual(self.command("quake"), "quake")
        self.assertEqual(self.command("quake", supersampling=1.1, msaa=4), "quake --supersampling 1.1 --msaa 4")

    def test_mission_packs(self):
        with self.assertRaisesRegex(PortError, "hipnotic/pak0.pak"):
            self.command("hipnotic")
        self.add("hipnotic/pak0.pak", "rogue/pak0.pak")
        self.port.rescan()
        self.assertEqual(self.command("hipnotic"), "quake -hipnotic")
        self.assertEqual(self.command("rogue", msaa=2), "quake --msaa 2 -rogue")

    def test_mod_folders(self):
        self.add("Arcane/pak0.pak", "my mod/progs.dat", "loose/maps/a.bsp", "mod1.5/pak0.pak", "notes/readme.txt")
        self.port.rescan()
        self.assertEqual({g["title"] for g in self.port.games if g["group"] == "found"},
                         {"Arcane", "my mod", "loose", "mod1.5"})
        self.assertEqual(self.command("folder:Arcane"), "quake -game Arcane")
        self.assertEqual(self.command("folder:my mod"), 'quake -game "my mod"')
        with self.assertRaisesRegex(PortError, "Rename"):
            self.command("folder:mod1.5")

    def test_shareware_note(self):
        self.assertEqual(self.port.note(self.port.game("quake")), "")
        (self.data / "id1/PAK1.PAK").unlink()
        self.port.rescan()
        self.assertIn("shareware", self.port.note(self.port.game("quake")))


class Quake3(unittest.TestCase):
    ROOTS = "+set fs_basepath /sdcard/ioquake3Quest/ +set fs_homepath /sdcard/ioquake3Quest/ "

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "ioquake3Quest"
        self.add("baseq3/PAK0.PK3", *(f"baseq3/pak{i}.pk3" for i in range(1, 9)), "launcher_sprites/a.jpg", "temp/x.txt")
        self.port = Port.load(ROOT / "ports/quake3quest.json", data=self.data)

    def add(self, *names, content=b"PK"):
        for n in names:
            (self.data / n).parent.mkdir(parents=True, exist_ok=True)
            (self.data / n).write_bytes(content)
        if hasattr(self, "port"):
            self.port.rescan()

    def command(self, game_id, **choices):
        return self.port.command(self.port.game(game_id), {**self.port.spec["defaults"], **choices})

    def test_commands(self):
        self.assertEqual(self.command("quake3"), self.ROOTS + "+set fs_game baseq3 +set fs_basegame baseq3 +set vr_superSampling 1.1")
        self.assertTrue(self.command("quake3", supersampling=1.0).endswith("+set vr_superSampling 1"))
        with self.assertRaisesRegex(PortError, "missionpack/pak0.pk3"):
            self.command("teamarena")
        self.add("missionpack/pak0.pk3")
        self.assertIn("+set fs_game missionpack +set fs_basegame baseq3", self.command("teamarena"))
        self.assertIn("patch", self.port.note(self.port.game("teamarena")))

    def test_the_patch_is_needed_except_by_the_demo(self):
        (self.data / "baseq3/pak4.pk3").unlink()
        self.port.rescan()
        with self.assertRaisesRegex(PortError, "baseq3/pak4.pk3"):
            self.command("quake3")
        for i in (1, 2, 3, 5, 6, 7, 8):
            (self.data / f"baseq3/pak{i}.pk3").unlink()
        with open(self.data / "baseq3/PAK0.PK3", "wb") as f:
            f.truncate(self.port.spec["demo_size"])
        self.port.rescan()
        self.assertIn("fs_game baseq3", self.command("quake3"))

    def test_mod_folders(self):
        self.add("lvl/a.pk3", "my mod+/b.pk3", "Own/c.pk3")
        self.add("lvl/description.txt", content=b"^1..::LvL Pack: ^7The cream\n")
        self.assertEqual({g["title"] for g in self.port.games if g["group"] == "found"}, {"LvL Pack: The cream", "my mod+", "Own"})
        self.assertIn("+set fs_game lvl +set", self.command("folder:lvl"))
        self.assertIn('+set fs_game "my mod+" +set', self.command("folder:my mod+"))


class Jedi(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "JKXR"
        for g in ("JK2", "JK3"):
            for n in ("assets0.pk3", "Assets1.pk3", "assets2.pk3"):
                self.add(f"{g}/base/{n}")
        self.port = Port.load(ROOT / "ports/jkxr.json", data=self.data)

    def add(self, name, *inside):
        p = self.data / name
        p.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(p, "w") as z:
            for n in inside:
                z.writestr(n, b"x")
        if hasattr(self, "port"):
            self.port.rescan()

    def command(self, game_id, **choices):
        return self.port.command(self.port.game(game_id), {**self.port.spec["defaults"], **choices})

    def test_both_games(self):
        self.assertEqual(self.command("outcast"), "jo +set fs_homepath /sdcard/JKXR/JK2 +set vr_super_sampling 1")
        self.assertEqual(self.command("academy", supersampling=1.2), "ja +set fs_homepath /sdcard/JKXR/JK3 +set vr_super_sampling 1.2")
        self.assertEqual(self.port.note(self.port.game("outcast")), "")
        (self.data / "JK2/base/assets2.pk3").unlink()
        (self.data / "JK3/base/assets0.pk3").unlink()
        self.port.rescan()
        self.assertIn("patch", self.port.note(self.port.game("outcast")))
        with self.assertRaisesRegex(PortError, "JK3/base/assets0.pk3"):
            self.command("academy")

    def test_mods_stay_in_their_nested_folders(self):
        n = "nemesisofkatarn"
        self.add(f"JK2/{n}/{n}/{n}/{n}.pk3", "maps/bespinlevel1.bsp", "maps/b.bsp", "ui/newgame.menu")
        self.add("JK3/DarkForcesConversionMod/DarkForcesConversionMod/DFmod.pk3", "maps/secbase.bsp", "ui/dfmain.menu")
        self.assertEqual(self.command(f"folder:JK2/{n}/{n}/{n}"),
                         f"jo +set fs_homepath /sdcard/JKXR/JK2/{n}/{n} +set fs_game {n} +set vr_super_sampling 1")
        self.assertEqual(self.command("folder:JK3/DarkForcesConversionMod/DarkForcesConversionMod"),
                         "ja +set fs_homepath /sdcard/JKXR/JK3/DarkForcesConversionMod +set fs_game DarkForcesConversionMod +set vr_super_sampling 1")
        self.assertEqual({g["title"] for g in self.port.games if g["group"] == "found"}, {"Nemesis of Katarn", "Dark Forces"})

    def test_a_mod_without_a_menu_starts_in_its_map(self):
        self.add("JK2/TheLadder/l.pk3", "maps/ladder.bsp", "maps/other.bsp")
        self.add("JK3/my mod/m.pk3", "maps/one.bsp", "maps/mp/duel.bsp")
        self.add("JK3/two/m.pk3", "maps/one.bsp", "maps/two.bsp")
        self.assertTrue(self.command("folder:JK2/TheLadder").endswith(" +map ladder"))
        self.assertIn('+set fs_game "my mod" ', self.command("folder:JK3/my mod"))
        self.assertTrue(self.command("folder:JK3/my mod").endswith(" +map one"))
        self.assertNotIn("+map", self.command("folder:JK3/two"))

    def test_a_folder_name_that_would_start_the_other_game(self):
        self.add("JK2/ninja/m.pk3", "maps/one.bsp")
        self.add("JK3/ninja/m.pk3", "maps/one.bsp")
        with self.assertRaisesRegex(PortError, "ninja"):
            self.command("folder:JK2/ninja")
        self.assertIn("fs_game ninja", self.command("folder:JK3/ninja"))


class GoldSrc(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "xash"
        self.add("valve/liblist.gam", "valve/maps/c0a0.bsp", "valve/maps/c5a1.bsp", "bshift/Liblist.gam", "bshift/maps/BA_Tram1.bsp",
                 "bshift/maps/ba_outro.bsp", "gearbox/liblist.gam", "gearbox/pak0.pak")
        self.port = Port.load(ROOT / "ports/lambda1vr.json", data=self.data)

    def add(self, *names):
        for n in names:
            (self.data / n).parent.mkdir(parents=True, exist_ok=True)
            (self.data / n).write_bytes(b"x")
        if hasattr(self, "port"):
            self.port.rescan()

    def command(self, game_id, **choices):
        return self.port.command(self.port.game(game_id), {**self.port.spec["defaults"], **choices})

    def test_the_three_games(self):
        self.assertEqual(self.command("halflife"), "xash3d -game valve")
        self.assertEqual(self.command("blueshift", supersampling=1.2, msaa=4), "xash3d --supersampling 1.2 -game bshift")
        self.assertEqual(self.command("opposingforce"), "xash3d -game gearbox")

    def test_expansions_need_half_life(self):
        (self.data / "valve/maps/c0a0.bsp").unlink()
        self.port.rescan()
        with self.assertRaisesRegex(PortError, "valve/maps/c0a0.bsp or valve/pak0.pak"):
            self.command("opposingforce")

    def test_mod_folders(self):
        self.add("Azure/liblist.gam", "Azure/maps/one.bsp", "bad name/liblist.gam", "bad name/maps/one.bsp", "nothing/readme.txt", "empty/liblist.gam")
        self.assertEqual([g["title"] for g in self.port.games if g["group"] == "found"], ["Azure", "bad name"])
        self.assertEqual(self.command("folder:Azure"), "xash3d -game Azure")
        with self.assertRaisesRegex(PortError, "bad name"):
            self.command("folder:bad name")


class Doom3(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "Doom3Quest"
        self.add(*(f"base/pak00{i}.pk4" for i in range(9)), "base/pak399.pk4", "base/demo00.pk4", "d3xp/pak000.pk4", "d3xp/Pak001.pk4",
                 "config/base/doom3quest.cfg", "saves_v1.3/base/savegames/a.save")
        self.port = Port.load(ROOT / "ports/doom3quest.json", data=self.data)

    def add(self, *names):
        for n in names:
            (self.data / n).parent.mkdir(parents=True, exist_ok=True)
            (self.data / n).write_bytes(b"x")
        if hasattr(self, "port"):
            self.port.rescan()

    def command(self, game_id, **choices):
        return self.port.command(self.port.game(game_id), {**self.port.spec["defaults"], **choices})

    def test_the_games(self):
        self.assertEqual(self.command("doom3", supersampling=1.4, msaa=4), "Doom3Quest", "the game keeps its own picture settings")
        self.assertEqual(self.command("evil"), "Doom3Quest +set fs_game d3xp")
        with self.assertRaisesRegex(PortError, "lm_pak.pk4"):
            self.command("lostmission")
        self.add("d3le/lm_pak.pk4", "d3le/pak399lm.pk4")
        self.assertEqual(self.command("lostmission"), "Doom3Quest +set fs_game d3le +set fs_game_base d3xp")

    def test_what_a_game_needs_from_the_others(self):
        self.add("d3le/lm_pak.pk4")
        (self.data / "d3xp/pak000.pk4").unlink()
        self.port.rescan()
        self.assertEqual(self.port.game("doom3")["missing"], [])
        self.assertEqual(self.port.game("lostmission")["missing"], ["d3xp/pak000.pk4"])
        (self.data / "base/pak008.pk4").unlink()
        self.port.rescan()
        self.assertEqual(self.port.game("evil")["missing"], ["base/pak008.pk4", "d3xp/pak000.pk4"])

    def test_only_the_demo(self):
        for i in range(9):
            (self.data / f"base/pak00{i}.pk4").unlink()
        self.port.rescan()
        self.assertEqual(len(self.port.game("doom3")["missing"]), 9)

    def test_mod_folders(self):
        self.add("cdoom/pak400.pk4", "cdoom/pak399cd.pk4", "MyMod/a.pk4", "bad name/a.pk4", "tfphobos/pak399tfp.pk4", "notes/readme.txt")
        self.assertEqual({g["title"] for g in self.port.games if g["group"] == "found"}, {"Classic Doom 3", "MyMod", "bad name"})
        self.assertEqual(self.command("folder:cdoom"), "Doom3Quest +set fs_game cdoom")
        self.assertIn("no use button", self.port.game("folder:cdoom")["note"])
        self.assertEqual(self.command("folder:MyMod"), "Doom3Quest +set fs_game MyMod +set fs_game_base d3xp")
        with self.assertRaisesRegex(PortError, "bad name"):
            self.command("folder:bad name")


class Quake2(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "Quake2Quest"
        self.data.mkdir()
        self.port = Port.load(ROOT / "ports/quake2quest.json", data=self.data)

    def test_the_game(self):
        game = self.port.game("quake2")
        self.assertEqual(game["missing"], ["pak0.pak"])
        with self.assertRaisesRegex(PortError, "pak0.pak"):
            self.port.command(game, self.port.spec["defaults"])
        (self.data / "Pak0.pak").write_bytes(b"x")
        self.port.rescan()
        game = self.port.game("quake2")
        self.assertEqual(self.port.command(game, self.port.spec["defaults"]), "quake2")
        self.assertEqual((self.port.note(game), self.port.settings), ("", []))

    def test_the_demo_says_so(self):
        (self.data / "pak0.pak").write_bytes(b"x")
        self.port.spec["demo_size"] = 1
        self.port.rescan()
        self.assertIn("demo", self.port.note(self.port.game("quake2")))

    def test_the_stock_command_is_left_alone(self):
        (self.data / "commandline.txt").write_bytes(b"quake2")
        self.port.activate("quake2")
        self.assertEqual([p.name for p in self.data.iterdir()], ["commandline.txt"])


class Rtcw(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "RTCWQuest"
        (self.data / "Main").mkdir(parents=True)
        self.port = Port.load(ROOT / "ports/rtcwquest.json", data=self.data)

    def add(self, *names):
        for n in names:
            (self.data / "Main" / n).write_bytes(b"x")
        self.port.rescan()
        return self.port.game("rtcw")

    def test_the_game(self):
        self.assertEqual(self.add()["missing"], ["Main/pak0.pk3", "Main/sp_pak1.pk3"])
        game = self.add("PAK0.pk3", "sp_vpak8.pk3", "z_vr_assets.pk3")
        with self.assertRaisesRegex(PortError, "sp_pak1.pk3"):
            self.port.command(game, self.port.spec["defaults"])
        game = self.add("sp_pak1.pk3", "sp_pak2.pk3")
        self.assertEqual(self.port.command(game, self.port.spec["defaults"]), "rtcw")
        self.assertIn("sp_pak3.pk3, sp_pak4.pk3", self.port.note(game))
        game = self.add("sp_pak3.pk3", "sp_pak4.pk3")
        self.assertEqual((self.port.note(game), self.port.settings), ("", []))

    def test_the_demo_needs_one_file_and_says_so(self):
        self.port.spec["demo_size"] = 1
        game = self.add("pak0.pk3")
        self.assertEqual(game["missing"], [])
        self.assertIn("demo", self.port.note(game))

    def test_the_stock_command_is_left_alone(self):
        (self.data / "commandline.txt").write_bytes(b"rtcw")
        self.port.activate("rtcw")
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), ["Main", "commandline.txt"])


class Prey(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "PreyVR"
        (self.data / "preybase").mkdir(parents=True)
        self.port = Port.load(ROOT / "ports/preyvr.json", data=self.data)

    def add(self, *names):
        for n in names:
            (self.data / "preybase" / n).write_bytes(b"x")
        self.port.rescan()
        return self.port.game("prey")

    def test_the_game_starts_without_a_command_line(self):
        self.assertEqual(len(self.add("vr_support.pk4", "lostcity.pk4")["missing"]), 5)
        game = self.add("PAK000.pk4", "pak001.pk4", "pak002.pk4", "pak003.pk4")
        with self.assertRaisesRegex(PortError, "pak004.pk4"):
            self.port.command(game, self.port.spec["defaults"])
        game = self.add("pak004.pk4")
        command = self.port.command(game, self.port.spec["defaults"])
        self.assertEqual((command, self.port.note(game), self.port.settings), ("", "", []))
        self.port.activate(command)
        self.assertEqual([p.name for p in self.data.iterdir()], ["preybase"], "nothing is written")

    def test_the_demo_says_so(self):
        game = self.add("demo00.pk4")
        self.assertEqual(game["missing"], [])
        self.assertIn("demo", self.port.note(game))
        self.assertIn("preybase/pak001.pk4", self.add("pak000.pk4")["missing"], "no longer the demo")


class Raze(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "RazeXR"
        self.add("raze/duke/DUKE3D.GRP", "raze/shadowwarrior/Sw.grp", "sprites/blood.jpg")
        self.port = Port.load(ROOT / "ports/razexr.json", data=self.data)

    def add(self, *names):
        for n in names:
            (self.data / n).parent.mkdir(parents=True, exist_ok=True)
            (self.data / n).write_bytes(b"x")

    def command(self, game_id, **choices):
        return self.port.command(self.port.game(game_id), {**self.port.spec["defaults"], **choices})

    def test_base_games_use_the_real_file_name(self):
        self.assertEqual({g["id"] for g in self.port.games if not g["missing"]}, {"duke", "shadowwarrior"})
        self.assertEqual(self.command("duke"), "raze -gamegrp raze/duke/DUKE3D.GRP")
        self.assertEqual(self.command("shadowwarrior"), "raze -gamegrp raze/shadowwarrior/Sw.grp")
        self.assertEqual(self.command("duke", supersampling=1.2, msaa=4),
                         "raze --supersampling 1.2 -gamegrp raze/duke/DUKE3D.GRP")

    def test_addons_bring_their_base_game(self):
        with self.assertRaisesRegex(PortError, "TD.GRP or raze/shadowwarrior/TWINDRAG.GRP"):
            self.command("twindragon")
        self.add("raze/duke/DukeDC.grp", "raze/shadowwarrior/twindrag.grp", "raze/rampage/GAME66.CON")
        self.port.rescan()
        self.assertEqual(self.command("dukedc"), "raze -secondary_path raze/duke -gamegrp DukeDC.grp")
        self.assertEqual(self.command("twindragon"), "raze -secondary_path raze/shadowwarrior -gamegrp twindrag.grp")
        self.assertEqual(self.port.game("route66")["missing"], ["raze/rampage/REDNECK.GRP"])

    def test_cryptic_passage_zipped_or_loose(self):
        self.add(*(f for f in self.port.game("blood")["files"]))
        for own in ("cryptic.zip", "Cryptic.ini", "addons/Cryptic Passage/CRYPTIC.INI"):
            self.add("raze/blood/" + own)
            self.port.rescan()
            self.assertEqual(self.command("cryptic"), "raze -secondary_path raze/blood -cryptic")
            (self.data / "raze/blood" / own).unlink()

    def test_shareware_note(self):
        duke = self.port.game("duke")
        self.assertEqual(self.port.note(duke), "")
        with open(self.data / "raze/duke/DUKE3D.GRP", "wb") as f:
            f.truncate(duke["shareware"]["size"])
        self.assertIn("shareware", self.port.note(duke))


class Files(Base):
    def test_activate_keeps_copies_and_restore_swaps(self):
        self.port.command_file.write_text("hand written\n")
        self.port.activate("one")
        self.port.activate("two")
        self.port.activate("two")  # playing the same game again must not lose the previous one
        self.assertEqual((self.data / "commandline.original.txt").read_text(), "hand written\n")
        self.assertEqual(self.port.current_command(), "two")
        self.port.restore()
        self.assertEqual(self.port.current_command(), "one")
        self.port.restore()
        self.assertEqual(self.port.current_command(), "two")
        self.assertEqual([p.name for p in self.data.glob("commandline.txt.*")], ["commandline.txt.bak"])

    def test_not_installed(self):
        port = DoomPort(SPEC, home=self.home / "elsewhere")
        self.assertFalse(port.installed)
        with self.assertRaisesRegex(PortError, "isn't installed"):
            port.activate("x")

    def test_microsd_install(self):
        card = self.home / "card/com.drbeef.questzdoom"
        (card / "lepton-data/external/QuestZDoom/wads").mkdir(parents=True)
        (self.port.anchor / "deployment.json").write_text(json.dumps({"base": str(card)}))
        self.assertEqual(DoomPort(SPEC, home=self.home).data, card / "lepton-data/external/QuestZDoom")

    def test_state_survives_and_tolerates_damage(self):
        doom = self.port.game("doom")
        self.state.change(self.port, doom, favourite=True, msaa=4)
        self.state.played(self.port, doom)
        again = State(self.state.path)
        self.assertEqual(again.settings(self.port, doom)["msaa"], 4)
        self.assertEqual(again.recent_rank(self.port, doom), 0)
        again.reset(self.port, doom)
        self.assertEqual(again.settings(self.port, doom)["msaa"], 1)
        self.assertTrue(again.favourite(self.port, doom))
        for junk in ("{broken", "[]", '{"games": 3}'):
            self.state.path.write_text(junk)
            self.assertEqual(State(self.state.path).games, {})


class Steam(Base):
    def vdf(self, exe, appid):
        entry = b"\0" + b"0\0" + b"\x02appid\0" + struct.pack("<I", appid) + b"\x01Exe\0" + exe.encode() + b"\0" \
            + b"\0tags\0" + b"\x010\0Doom\0" + b"\x08" + b"\x08"
        p = self.home / ".local/share/Steam/userdata/1/config/shortcuts.vdf"
        p.parent.mkdir(parents=True)
        p.write_bytes(b"\0shortcuts\0" + entry + b"\x08\x08")

    def test_finds_the_port(self):
        self.assertIsNone(steam.find_appid(self.port))
        self.vdf(f'"{self.port.anchor / "launch.sh"}"', 2475608164)
        self.assertEqual(steam.find_appid(self.port), 2475608164)

    def test_other_or_damaged_entries(self):
        self.vdf('"/somewhere/else"', 5)
        self.assertIsNone(steam.find_appid(self.port))
        next(self.home.glob(".local/share/Steam/userdata/*/config/shortcuts.vdf")).write_bytes(b"\0shortcuts\0\x09")
        self.assertIsNone(steam.find_appid(self.port))

    def test_own_artwork(self):
        app = self.home / "Applications/vr-port-manager"
        self.assertEqual(steam.add_artwork(self.home, app), 0)  # not in the library
        self.vdf(f'"{app / "launch.sh"}"', 77)
        grid = self.home / ".local/share/Steam/userdata/1/config/grid"
        self.assertEqual(steam.add_artwork(self.home, app), 0)  # no pictures in the package
        self.assertFalse(grid.exists())
        shutil.copytree(ROOT / "assets", app / "assets")
        grid.mkdir()
        (grid / "77p.jpg").write_bytes(b"chosen by the user")
        (grid / "77.json").write_text("{}")
        self.assertEqual(steam.add_artwork(self.home, app), 3)
        self.assertEqual({p.name for p in grid.iterdir()}, {"77.json", "77.png", "77p.jpg", "77_hero.png", "77_logo.png"})
        self.assertEqual((grid / "77p.jpg").read_bytes(), b"chosen by the user")
        self.assertEqual(steam.add_artwork(self.home, app), 0)

    def test_launch_request(self):
        cmd = steam.launch_command(2475608164, 42)
        self.assertEqual(cmd[-2:], ["42", "steam://rungameid/10632656102124158976"])

    def test_running_ports(self):
        """podman has to be started by systemd, or its helper keeps this app "running" in Steam."""
        answer = mock.Mock(stdout="lepton-steamlaunch-2475608164\nsomething-else\n")
        with mock.patch.object(steam.subprocess, "run", return_value=answer) as run:
            self.assertEqual(steam.running(), {2475608164})
        self.assertEqual(run.call_args.args[0][:2], ["systemd-run", "--user"])
        with mock.patch.object(steam.subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(steam.running(), set())


if __name__ == "__main__":
    unittest.main()
