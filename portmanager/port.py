"""A port (QuestZDoom, QuakeQuest, RazeXR, Quake3Quest, JKXR, Lambda1VR): its catalogue, its files on the Frame and its command line.

Everything specific to one port lives in ports/<id>.json. No Qt in here, so all of it can be tested anywhere.
"""
import json
import os
import re
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

GAME_EXT = {".wad", ".pk3", ".pk7", ".ipk3", ".ipk7", ".zip"}
MAX_ARGS = 250  # the engine allocates 255 argv slots and doesn't check


def on_disk(base, rel):
    """base/rel, using names that are already there in another case, so nothing ends up on the Frame twice."""
    at = Path(base)
    for part in PurePosixPath(rel).parts:
        try:
            names = os.listdir(at)
        except OSError:
            names = []
        if part not in names:
            part = next((n for n in names if n.lower() == part.lower()), part)
        at = at / part
    return at


class PortError(Exception):
    """Something the player should read; the text is shown as is."""


def quote(arg):
    """Quote for the engine's own parser, which only knows double quotes."""
    if '"' in arg:
        raise PortError(f"The engine can't load a file with a quote mark in its name: {arg}")
    return f'"{arg}"' if re.search(r"\s", arg) else arg


def write_atomic(path, text):
    """Replace a file in one step and keep its permissions (the engine reads it from inside a container)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o640
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


class Port:
    """What every port shares. How an engine finds its games and takes its arguments is in the styles below."""

    def __init__(self, spec, home=None, data=None):
        self.spec = spec
        self._fixed_data = data
        self.id, self.title, self.package = spec["id"], spec["title"], spec["package"]
        self.home = Path(home or Path.home())
        self.anchor = self.home / "Applications" / "quest-frame" / self.package
        self.files = {}  # lower-case name -> real name: the Frame's file system is case-sensitive, people aren't
        self.games = []
        self.rescan()

    @staticmethod
    def load(path, **kw):
        spec = json.loads(Path(path).read_text(encoding="utf-8"))
        return STYLES[spec["style"]](spec, **kw)

    # ---- where things are ----

    def deployment(self):
        try:
            return json.loads((self.anchor / "deployment.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _find_data(self):
        """/sdcard/<folder> of this port. FramePort can keep a game on a microSD card: deployment.json says where."""
        if self._fixed_data:
            return Path(self._fixed_data)
        base = Path(self.deployment().get("base") or self.anchor)
        return base / "lepton-data" / "external" / self.spec["folder"]

    @property
    def installed(self):
        return self.data.is_dir()

    @property
    def command_file(self):
        return self.data / "commandline.txt"

    # ---- what is there ----

    def rescan(self):
        self.data = self._find_data()
        self.files = self._index()
        self.games = [{"mods": [], **g} for g in self.spec["games"]] + self._found_games()
        for g in self.games:
            g["missing"] = self._missing(g)

    def _missing(self, game):
        """"a|b" in a list of needed files means that either will do."""
        return [f.replace("|", " or ") for f in self.needs(game) if not self.resolve(f)]

    def _found_games(self):
        return []

    def _listdir(self, folder=""):
        try:
            return sorted(os.listdir(self.data / folder))
        except OSError:
            return []

    def resolve(self, name):
        return self.files.get(name.lower())

    def needs(self, game):
        return game["files"]

    def whole(self, game):
        """The files to count for a game when it has more than the ones that are asked for; None: just those."""
        return None

    def removing(self, name):
        """Called before a file is deleted."""

    def sets(self):
        """[(title, [files])]: what can be removed, in portions that make sense to a player."""
        raise NotImplementedError

    def _walk(self, folder):
        return [Path(at, n).relative_to(self.data).as_posix() for at, _, names in os.walk(self.data / folder) for n in sorted(names)]

    def mods_for(self, game):
        return []

    def usable(self, game, mods):
        """The chosen mods that will really load."""
        return mods

    def add_ons(self, game):
        """Other entries of the library that start from this game."""
        return []

    def note(self, game):
        return game["note"]

    def lacks(self, entry):
        """Titles of what a download also needs before it can be played, as far as that isn't on the Frame."""
        return [title for file, title in entry.get("after", {}).items() if not self.resolve(file)]

    def art(self, game):
        """The cover of a game, or None. "@port" stands for the port's own cover."""
        if game["art"] == "@port":
            return self.cover()
        path = self.data / self.spec["art"] / game["art"] if game["art"] else None
        return path if path and path.is_file() else None

    def cover(self):
        path = self.anchor / "artwork" / "landscape.jpg"  # put there by FramePort
        return path if path.is_file() else None

    def game(self, game_id):
        for g in self.games:
            if g["id"] == game_id:
                return g
        raise PortError("That game is no longer on the Frame.")

    # ---- the command line ----

    def _join(self, args):
        if len(args) > MAX_ARGS:
            raise PortError("That's more mods than the engine can load. Turn some off.")
        return " ".join(quote(a) for a in args)

    def _quality(self, settings):
        """Only what differs from the engine's own settings, so an untouched game starts exactly as it does by itself."""
        args = []
        if settings["supersampling"] != self.spec["defaults"]["supersampling"]:
            args += ["--supersampling", f"{settings['supersampling']:g}"]
        if "msaa" in self.settings and settings["msaa"] != self.spec["defaults"]["msaa"]:
            args += ["--msaa", str(settings["msaa"])]
        return args

    @property
    def settings(self):
        """The settings that do something in this port."""
        return self.spec.get("settings", ["supersampling", "msaa"])

    def _check(self, game):
        missing = self._missing(game)
        if missing:
            raise PortError(f"{game['title']} is missing {', '.join(missing)}.")

    def current_command(self):
        try:
            return self.command_file.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return ""

    def activate(self, command):
        """Same safety copies as the qzd script: the first hand-written file once, and the previous one always."""
        if not self.installed:
            raise PortError(f"{self.title} isn't installed on this Frame.")
        old = self.current_command()
        if old == command:
            return
        if old:
            original = self.data / "commandline.original.txt"
            if not original.exists():
                write_atomic(original, old + "\n")
            write_atomic(self.data / "commandline.txt.bak", old + "\n")
        write_atomic(self.command_file, command + "\n")

    def restore(self):
        """Swap back to the previous command line; doing it twice returns to where you were."""
        try:
            previous = (self.data / "commandline.txt.bak").read_text(encoding="utf-8").strip()
        except OSError:
            raise PortError("There is no earlier command line to go back to.") from None
        self.activate(previous)


class DoomPort(Port):
    """QuestZDoom: a base game (-iwad) plus any number of files (-file)."""

    def _index(self):
        return {f"{folder}/{name}".lower(): f"{folder}/{name}" for folder in self.spec["scan"]
                for name in self._listdir(folder) if Path(name).suffix.lower() in GAME_EXT}

    def needs(self, game):
        return [game["iwad"], *([game["beside"]] if "beside" in game else []), *game["files"]]

    def twin(self, name):
        """A second name for a base game, in the only folder where the engine looks for the game an expansion belongs to."""
        return self.data / Path(name).name.lower()

    def activate(self, command):
        args = {a.lower() for a in command.split()}
        for g in self.spec["games"]:
            if "beside" in g and g["iwad"].lower() in args and self.resolve(g["beside"]):
                name = self.resolve(g["beside"])
                if not on_disk(self.data, self.twin(name).name).exists():
                    os.link(self.data / name, self.twin(name))  # takes no room
        super().activate(command)

    def removing(self, name):
        twin = self.twin(name)
        if name.lower() in {g["beside"].lower() for g in self.spec["games"] if "beside" in g} \
                and twin.exists() and twin.samefile(self.data / name):
            twin.unlink()

    def known_files(self):
        """{lower-case file name: its place} for every file in the catalogue."""
        names = [f for g in self.spec["games"] for f in self.needs(g)] + [m["file"] for m in self.spec["mods"]]
        return {n.rpartition("/")[2].lower(): n for n in names + self.spec["leftovers"]}

    def title_of(self, name):
        for m in self.spec["mods"]:
            if m["file"].lower() == name.lower():
                return m["title"]
        games = [g for g in self.spec["games"] if name.lower() in (f.lower() for f in self.needs(g))]
        own = [g for g in games if g["iwad"].lower() == name.lower() and not g["files"] or name.lower() in (f.lower() for f in g["files"])]
        return own[0]["title"] if own else Path(name).name

    def sets(self):
        return [(self.title_of(name), [name]) for name in self.files.values()]

    def lacks(self, entry):
        own = {f.lower() for f in entry["files"]}
        missing = [[f for f in self.needs(g) if f.lower() not in own and not self.resolve(f)]
                   for g in self.spec["games"] if own & {f.lower() for f in self.needs(g)}]
        names = {f.lower(): e["title"] for e in self.spec.get("get", []) + self.spec.get("by_hand", []) for f in e["files"]}
        return list(dict.fromkeys(names.get(f.lower()) or self.title_of(f) for f in min(missing, key=len))) if missing else []

    def _claimed(self):
        used = {m["file"].lower() for m in self.spec["mods"]}
        used |= {f.lower() for f in self.spec["leftovers"]}  # parts of games that aren't complete here
        for g in self.spec["games"]:
            used |= {f.lower() for f in [g["iwad"], *g["files"]]}
        return used

    def _found_games(self):
        """Base games in wads/ that the catalogue doesn't know."""
        out, used = [], self._claimed()
        for key, name in self.files.items():
            if not key.startswith("wads/") or key in used:
                continue
            if key.endswith(".wad"):
                try:
                    with open(self.data / name, "rb") as f:
                        if f.read(4) != b"IWAD":
                            continue
                except OSError:
                    continue
            out.append({"id": "file:" + key, "title": Path(name).stem, "group": "found", "family": "other",
                        "iwad": name, "files": [], "mods": list(self.spec["default_tools"]), "art": "",
                        "note": "Found in your wads folder. VR Port Manager doesn't know this one, so it may need extra files."})
        return out

    def _known(self, name):
        return next((m for m in self.spec["mods"] if m["file"].lower() == name.lower()), {"file": name})

    @staticmethod
    def clash(a, b):
        """Two mods that replace the same things. "clashes" names files or whole "only_one" groups."""
        if a["file"].lower() == b["file"].lower():
            return False
        return bool(a.get("only_one") and a.get("only_one") == b.get("only_one")) or any(
            y["file"] in x.get("clashes", []) or y.get("only_one") in x.get("clashes", []) for x, y in ((a, b), (b, a)))

    def fits(self, mod, game):
        """Whether a known mod is made for a game. "for" and "not" name families, games or base games."""
        kinds = {"any", game["family"], game["id"], game["iwad"]}
        own = [f.lower() for f in game["files"]]
        return bool(kinds & set(mod["for"])) and not kinds & set(mod.get("not", [])) and mod["file"].lower() not in own \
            and not any(self.clash(mod, self._known(f)) for f in own)

    def usable(self, game, mods):
        """Without the ones that don't fit the game, that need another mod that is off or gone, or that clash with
        one chosen later: the engine quits when two mods define the same setting."""
        known = {m["file"].lower() for m in self.spec["mods"]}
        mods = [m for m in mods if self.resolve(m) and (m.lower() not in known or self.fits(self._known(m), game))]
        mods = self._with_needs(game, mods)
        kept = []
        for m in reversed(mods):
            if not any(self.clash(self._known(m), self._known(k)) for k in kept):
                kept.insert(0, m)
        return self._with_needs(game, kept)

    def _with_needs(self, game, mods):
        while True:
            on = {f.lower() for f in [*mods, *game["files"]]}
            kept = [m for m in mods if self._known(m).get("needs", m).lower() in on]
            if kept == mods:
                return mods
            mods = kept

    def toggled(self, game, mods, name):
        """The chosen mods after switching one: what clashes with it goes off, what belongs to it comes along."""
        mods = self.usable(game, mods)
        if name.lower() in {m.lower() for m in mods}:
            return self.usable(game, [m for m in mods if m.lower() != name.lower()])
        new = [name]
        for n in new:  # grows while it runs
            m = self._known(n)
            new += [f for f in [m.get("needs"), *m.get("brings", [])] if f and f not in new and self.resolve(f)]
        kept = [m for m in mods if m not in new and not any(self.clash(self._known(m), self._known(n)) for n in new)]
        return self.usable(game, kept + new)

    def add_ons(self, game):
        """The map packs and conversions on this Frame that start from this base game."""
        if game["files"] or game["group"] == "found":
            return []
        return [g for g in self.games if g["files"] and g["iwad"] == game["iwad"] and g["id"] != game["id"] and not g["missing"]]

    def mods_for(self, game):
        """Mods to offer for a game: the ones made for it first, then every file nobody knows."""
        defaults = {m.lower() for m in game["mods"]}
        out = [{**m, "present": bool(self.resolve(m["file"]))} for m in self.spec["mods"] if self.fits(m, game)]
        used = self._claimed()
        for key, name in self.files.items():
            if key.startswith("mods/") and key not in used:
                out.append({"file": name, "title": Path(name).name, "kind": "Your other files", "for": ["any"],
                            "present": True})
        return [m for m in out if m["present"] or m["file"].lower() in defaults]

    def load_order(self, chosen):
        """Catalogue order, with unknown files after the known mods and before the tools (laser sight, cheats, weapon wheel)."""
        rank = {m["file"].lower(): i for i, m in enumerate(self.spec["mods"])}
        tools = {m["file"].lower() for m in self.spec["mods"] if m["kind"] == "Tools"}
        return sorted(chosen, key=lambda f: (f.lower() in tools, rank.get(f.lower(), 9999), f.lower()))

    def command(self, game, settings):
        self._check(game)
        mods = [self.resolve(m) for m in self.load_order(self.usable(game, settings["mods"]))]
        args = [self.spec["program"], "--supersampling", f"{settings['supersampling']:g}",
                "--msaa", str(settings["msaa"])]
        args += ["-iwad", self.resolve(game["iwad"])]
        files = [self.resolve(f) for f in game["files"]] + mods
        if files:
            args += ["-file", *files]
        return self._join(args + self.spec["tail"])


class QuakePort(Port):
    """QuakeQuest: every game is a folder. id1 always loads; mission packs have a switch, other mods use -game."""

    BASE = "id1"

    def _index(self):
        # Folder names keep their case, because the engine asks for exactly "id1", "hipnotic" and so on.
        return {f"{folder}/{name.lower()}": f"{folder}/{name}" for folder in self._listdir()
                if (self.data / folder).is_dir() for name in self._listdir(folder)
                if Path(name).suffix.lower() in (".pak", ".pk3") or name.lower() in ("progs.dat", "maps")}

    def resolve(self, name):
        folder, _, file = name.partition("/")
        return self.files.get(f"{folder}/{file.lower()}")

    def sets(self):
        titles = {k["file"]: k["title"] for k in self.spec["paks"]}
        known = {f.split("/")[0] for f in titles}
        packs = self._packs()
        out = [(titles.get(key, name), [name]) for key, name in self.files.items()
               if key.split("/")[0] in known and key.endswith((".pak", ".pk3"))]
        for folder in dict.fromkeys(k.split("/")[0] for k in self.files if k.split("/")[0] not in known):
            # saved games and settings stay
            out.append((f"Quake mod: {packs.get(folder.lower(), {}).get('title', folder)}", [f for f in self._walk(folder) if not f.lower().endswith((".sav", ".cfg", ".txt"))]))
        return out

    def _packs(self):
        """The mods that can be downloaded, by folder name."""
        return {e["files"][0].rstrip("/").lower(): e for e in self.spec.get("get", [])}

    def lacks(self, entry):
        return [k["title"] for k in self.spec["paks"][:2] if not self.resolve(k["file"])]

    def _found_games(self):
        packs = self._packs()
        known = {self.BASE} | {f.split("/")[0] for g in self.spec["games"] for f in g["files"]}
        out = []
        for folder in dict.fromkeys(key.split("/")[0] for key in self.files):
            if folder in known:
                continue
            pack = packs.get(folder.lower())
            if pack:  # the start map is named for packs that would otherwise begin with Quake's own first map
                out.append({"id": "folder:" + folder, "title": pack["title"], "group": "found", "files": ["id1/pak0.pak", "id1/pak1.pak"],
                            "args": ["-game", folder, *(["+map", pack["start"]] if "start" in pack else [])], "mods": [], "art": "",
                            "note": f"By {pack['by']}. {pack['note']}"})
                continue
            out.append({"id": "folder:" + folder, "title": folder, "group": "found", "files": ["id1/pak0.pak"],
                        "args": ["-game", folder], "mods": [], "art": "",
                        "note": "A mod folder on your Frame. Most mods need the full version of Quake."})
        return out

    def note(self, game):
        full = game.get("full_version")
        return game["without_it"] if full and not self.resolve(full) else game["note"]

    def command(self, game, settings):
        self._check(game)
        folder = game["args"][1] if game["args"][:1] == ["-game"] else ""
        if set(folder) & set('.:\\"'):  # the engine stops with an error on these
            raise PortError(f"QuakeQuest can't load a folder named {folder}. Rename it without dots or other marks.")
        return self._join([self.spec["program"], *self._quality(settings), *game["args"]])


class Quake3Port(QuakePort):
    """Quake3Quest: every game is a folder of PK3 files. baseq3 always loads, fs_game adds one more."""

    BASE = "baseq3"

    def lacks(self, entry):
        return Port.lacks(self, entry)

    def _index(self):
        return {k: v for k, v in super()._index().items() if k.endswith(".pk3")}

    def is_demo(self):
        """The port brings the demo's pak0.pk3 along, and that one has to do without the patch."""
        name = self.resolve("baseq3/pak0.pk3")
        try:
            return bool(name) and (self.data / name).stat().st_size == self.spec["demo_size"]
        except OSError:
            return False

    def needs(self, game):
        """The engine refuses to start the full game without all files of the 1.32 patch."""
        paks = [k["file"] for k in self.spec["paks"]]
        return (paks[:1] if self.is_demo() else paks) + game["files"]

    def mod_title(self, folder):
        """What the mod calls itself, without the engine's color codes and decoration."""
        try:
            with open(on_disk(self.data / folder, "description.txt"), encoding="utf-8", errors="replace") as f:
                text = re.sub(r"\^\w", "", f.readline(200))
        except OSError:
            text = ""
        return re.sub(r"^\W+", "", text).strip()[:60] or folder

    def _found_games(self):
        return [{"id": "folder:" + folder, "title": self.mod_title(folder), "group": "found", "files": [], "game": folder,
                 "mods": [], "art": "",
                 "note": "A mod folder on your Frame. Its maps, models and sounds work, but Quake3Quest always uses its own game "
                         "rules, so a mod that changes those won't play as intended."}
                for folder in dict.fromkeys(k.split("/")[0] for k in self.files) if folder not in self.spec["folders"]]

    def sets(self):
        patch = {k["file"] for k in self.spec["paks"]}
        files = {k: v for k, v in self.files.items() if k.split("/")[1] not in self.spec["own"]}  # the port puts its own back
        packs = [(e["title"], [f.lower() for f in e["files"]]) for e in self.spec.get("get", []) if e["group"] == "packs"]
        extra = {f for _, names in packs for f in names}
        out = [("Quake III Arena", [v for k, v in files.items() if k in patch]),
               ("Team Arena", [v for k, v in files.items() if k.startswith("missionpack/") and k not in extra])]
        out += [(title, [files[n] for n in names if n in files]) for title, names in packs]
        # saved games, settings, recordings and screenshots stay
        out += [(f"Mod: {g['title']}", [f for f in self._walk(g["game"]) if not f.lower().endswith((".cfg", ".sav", ".dm_68", ".jpg", ".tga"))])
                for g in self._found_games()]
        return out + [(v.split("/")[1], [v]) for k, v in files.items() if k.startswith("baseq3/") and k not in patch]

    def command(self, game, settings):
        self._check(game)
        root = f"/sdcard/{self.spec['folder']}/"
        # Without fs_homepath the engine can't make its save folder and hangs. The sharpness is always there because the
        # engine remembers the last one, so leaving it out wouldn't bring the normal one back.
        values = {"fs_basepath": root, "fs_homepath": root, "fs_game": game["game"], "fs_basegame": self.BASE,
                  "vr_superSampling": f"{settings['supersampling']:g}"}
        for v in values.values():
            quote(v)  # refuses quote marks
        # a "+" outside quotes would start the next setting
        return " ".join(f'+set {k} "{v}"' if re.search(r"[\s+]", v) else f"+set {k} {v}" for k, v in values.items())


_inside = {}


def names_inside(path):
    """The lower-case names in a PK3, remembered because this is asked on every look at the folder. None: unreadable."""
    try:
        st = path.stat()
        key = (str(path), st.st_size, st.st_mtime_ns)
        if key not in _inside:
            with zipfile.ZipFile(path) as z:
                _inside[key] = [n.lower() for n in z.namelist() if not n.endswith("/")]
        return _inside[key]
    except (OSError, zipfile.BadZipFile, ValueError, RuntimeError, NotImplementedError):
        return None


def single_player_maps(names):
    return [n[5:-4] for n in names if re.match(r"maps/(?!mp/)[^/]+\.bsp$", n)]


class JediPort(Port):
    """JKXR: two games in one port, Jedi Outcast in JK2 and Jedi Academy in JK3, each with a base folder of PK3 files.

    A mod is a folder next to base. It may sit in more folders of the same name, as the Quest helper left them: the
    engine finds it as long as fs_homepath names the folder around it.
    """

    def _index(self):
        return {f.lower(): f for top in self.spec["games_in"] for f in self._walk(top) if f.lower().endswith(".pk3")}

    def mod_folders(self):
        """The topmost folder with PK3 files in every folder next to base."""
        tops = {}
        for f in self.files.values():
            parts = f.split("/")
            if len(parts) > 2 and parts[1].lower() != "base":
                key, at = "/".join(parts[:2]).lower(), f.rpartition("/")[0]
                if key not in tops or at.count("/") < tops[key].count("/"):
                    tops[key] = at
        return list(tops.values())

    def _found_games(self):
        out = []
        for folder in self.mod_folders():
            top, name = folder.split("/")[0], folder.rpartition("/")[2]
            base = next(g for g in self.spec["games"] if g["top"] == top)
            known = self.spec["mods"].get(f"{top}/{name}".lower(), {})
            packs = [f for f in self.files.values() if f.rpartition("/")[0] == folder]
            names = [n for p in packs for n in names_inside(self.data / p) or []]
            maps = single_player_maps(names)
            menu = any(re.match(r"ui/(.*/)?\w*(main|newgame)\.menu$", n) for n in names)
            start = "" if menu else known.get("map") or (maps[0] if len(maps) == 1 else "")
            note = [known.get("note") or "A mod folder on your Frame, not tried in JKXR yet."]
            if start:
                note.append("It starts right in its first map.")
            elif not menu:
                note.append(f"It has no menu of its own, so you get the one of {base['title']}.")
            note.append(f"Its load list also shows your saved games of {base['title']}; loading one of those takes you to {base['title']}.")
            out.append({"id": "folder:" + folder, "title": known.get("title", name), "group": "found", "top": top, "folder": folder,
                        "files": [*base["files"], *packs], "map": start, "mods": [], "art": known.get("art", ""), "note": " ".join(note)})
        return out

    def art(self, game):
        path = on_disk(self.data / self.spec["art"], game["art"]) if game["art"] else None
        return path if path and path.is_file() else self.cover()

    def note(self, game):
        patch = game.get("patch")
        return f"{game['note']} {patch['without_it']}".strip() if patch and not self.resolve(patch["file"]) else game["note"]

    def sets(self):
        out, rest = [], dict(self.files)
        for g in self.spec["games"]:
            own = [f for k, f in rest.items() if re.fullmatch(rf"{g['top']}/base/assets[0-5]\.pk3", k, re.I)]
            out.append((g["title"], own))
        for g in self._found_games():
            # saved games, settings and screenshots stay
            out.append((f"Mod: {g['title']}", [f for f in self._walk(g["folder"])
                                               if not f.lower().endswith((".sav", ".cfg", ".log", ".jpg", ".tga", ".png"))]))
        used = {f for _, fs in out for f in fs}
        for key, f in rest.items():
            top, _, name = f.rpartition("/")
            if f not in used and key.split("/")[1] == "base" and name.lower() not in self.spec["own"]:  # the port puts its own back
                game = next(g["title"] for g in self.spec["games"] if g["top"] == top.split("/")[0])
                out.append((f"{self.spec['addons'].get(name.lower(), name)} ({game})", [f]))
        return out

    def command(self, game, settings):
        self._check(game)
        top = game["top"]
        engine = next(g["engine"] for g in self.spec["games"] if g["top"] == top)
        around, _, name = game.get("folder", f"{top}/").rpartition("/")
        # Without fs_homepath the engine can't make its save folder and quits when a level loads. The sharpness is always
        # there because the engine remembers the last one.
        values = {"fs_homepath": f"/sdcard/{self.spec['folder']}/{around}"}
        if name:
            values["fs_game"] = name
        values["vr_super_sampling"] = f"{settings['supersampling']:g}"
        start = game.get("map")
        if start:
            quote(start)
        for v in values.values():
            quote(v)  # refuses quote marks
        line = " ".join([engine, *(f'+set {k} "{v}"' if re.search(r"[\s+]", v) else f"+set {k} {v}" for k, v in values.items()),
                         *([f"+map {start}"] if start else [])])
        if engine != "ja" and "ja" in line:  # the port looks for these two letters anywhere in the line
            raise PortError(f"JKXR would start Jedi Academy because of the letters \"ja\" in {name}. Rename that folder.")
        return line


class RazePort(Port):
    """RazeXR: every game is a main file in a folder of its own.

    The engine only sees the file named with -gamegrp. That is enough for a base game, but an add-on also needs its
    base game found, so those name the whole folder with -secondary_path and pick the add-on in it by file name.
    """

    def sets(self):
        out = []
        for folder in self.spec["folders"]:
            files = self._walk(folder)
            single = {r["main"].lower(): r["title"] for r in self.spec["imports"] if r["to"] == folder and (r.get("alone") or not r.get("bring"))}
            rest = [f for f in files if Path(f).name.lower() not in single]
            out += [(single[Path(f).name.lower()], [f]) for f in files if f not in rest]
            whole = next((r["title"] for r in self.spec["imports"] if r["to"] == folder and r.get("bring") and not r.get("alone")), None)
            out.append((whole or f"Other files in {folder}", rest))
        return out

    def _index(self):
        folders = {name.rpartition("/")[0] for g in self.spec["games"] for f in g["files"] for name in f.split("|")}
        return {f"{folder}/{name.lower()}": f"{folder}/{name}" for folder in sorted(folders)
                for name in self._listdir(folder)}

    def resolve(self, name):
        for option in name.split("|"):
            folder, _, file = option.rpartition("/")
            if f"{folder}/{file.lower()}" in self.files:
                return self.files[f"{folder}/{file.lower()}"]
        return None

    def note(self, game):
        demo = game.get("shareware")
        if demo and self.resolve(demo["file"]):
            try:
                if (self.data / self.resolve(demo["file"])).stat().st_size == demo["size"]:
                    return demo["note"]
            except OSError:
                pass
        return game["note"]

    def command(self, game, settings):
        self._check(game)
        args = []
        for arg in game["args"]:  # "path:" and "name:" stand for a file as it is really called on the Frame
            kind, _, file = arg.partition(":")
            args.append(self.resolve(file) if kind == "path" else Path(self.resolve(file)).name if kind == "name" else arg)
        return self._join([self.spec["program"], *self._quality(settings), *args])


def liblist(text):
    """The settings in a liblist.gam or gameinfo.txt, with lower-case names."""
    return {k.lower(): v for k, v in re.findall(r'^[ \t]*(\w+)[ \t]+"([^"\r\n]*)"', text, re.M)}


class GoldSrcPort(Port):
    """Lambda1VR: Half-Life in valve, and every other game in a folder next to it, picked with -game.

    The other games also read Half-Life's own files. The port has game code for Blue Shift, Opposing Force and the two
    mods in the catalogue; any other mod gets Half-Life's.
    """

    BASE = "valve"
    KEPT = re.compile(r"(save/.+|screenshots/.+|[^/]+\.(cfg|bak|dem|tmp)|\.xash_id|gameinfo\.txt)$", re.I)  # the player's, or made by the engine

    def _index(self):
        """Only what tells the games apart: they have thousands of files."""
        out = {}
        for folder in self._listdir():
            if (self.data / folder).is_dir():
                for at in (folder, f"{folder}/maps"):
                    out.update({f"{at}/{n}".lower(): f"{at}/{n}" for n in self._listdir(at)})
        return out

    def resolve(self, name):
        return next((self.files[o.lower()] for o in name.split("|") if o.lower() in self.files), None)

    def needs(self, game):
        base = self.spec["games"][0]["files"]
        return game["files"] if game["folder"] == self.BASE else [*base, *game["files"]]

    def whole(self, game):
        return self._data_of(game["folder"])

    def _data_of(self, folder):
        return [f for f in self._walk(folder) if not self.KEPT.match(f.partition("/")[2])]

    def _found_games(self):
        out = []
        for folder in self._listdir():
            low = folder.lower()
            info = self.resolve(f"{folder}/liblist.gam|{folder}/gameinfo.txt")
            if low in self.spec["folders"] or not info:
                continue
            if not any(k.startswith(f"{low}/maps/") and k.endswith(".bsp") or re.fullmatch(rf"{re.escape(low)}/pak\d\.pak", k) for k in self.files):
                continue
            try:
                about = liblist((self.data / info).read_text(encoding="utf-8", errors="replace"))
            except OSError:
                about = {}
            known = self.spec["mods"].get(low)
            pack = next((e for e in self.spec.get("get", []) if e["files"] == [low + "/"]), None)
            if pack:
                out.append({"id": "folder:" + folder, "title": pack["title"], "group": "found", "folder": folder, "files": [info],
                            "start": pack["start"], "mods": [], "art": "", "note": f"By {pack['by']}. {pack['note']}"})
                continue
            out.append({"id": "folder:" + folder, "title": known["title"] if known else (about.get("game") or about.get("title") or folder).strip(),
                        "group": "found", "folder": folder, "files": [info], "mods": [], "art": "",
                        "note": "Lambda1VR has game code for this one, but it hasn't been tried on the Frame yet." if known else
                                "A mod folder on your Frame. Lambda1VR runs it with Half-Life's own game code, so a mod that changes "
                                "the rules or adds weapons won't play as intended."})
        return out

    def sets(self):
        return [(g["title"], self._data_of(g["folder"])) for g in self.spec["games"]] \
            + [(f"Mod: {g['title']}", self._data_of(g["folder"])) for g in self._found_games()]

    def command(self, game, settings):
        self._check(game)
        folder = game["folder"]
        if not re.fullmatch(r"[\w-]+", folder, re.ASCII):  # the port cuts its command line at every space, and the engine refuses dots
            raise PortError(f"Lambda1VR can't load a folder named {folder}. Rename it with only letters, digits, - and _.")
        return self._join([self.spec["program"], *self._quality(settings), "-game", folder,
                           *(["+map", game["start"]] if "start" in game else [])])


class Doom3Port(Port):
    """Doom3Quest: Doom 3 in base, and every other game in a folder next to it, picked with fs_game.

    Sharpness and smooth edges are in the game's own VR menu, which remembers them, so nothing is passed for them.
    """

    BASE = "base"
    OWN = re.compile(r"(pak399\w*\.pk4|demo0\d\.pk4|quest\d_default\.cfg)$", re.I)  # the port puts these there at every start
    KEPT = re.compile(r"[^/]+\.(cfg|spec)$", re.I)

    def _index(self):
        return {f"{folder}/{n}".lower(): f"{folder}/{n}" for folder in self._listdir() if (self.data / folder).is_dir()
                for n in self._listdir(folder) if n.lower().endswith(".pk4") and not self.OWN.match(n)}

    def _needs_of(self, folder):
        return next(g["files"] for g in self.spec["games"] if g["folder"] == folder)

    def needs(self, game):
        """Every game reads Doom 3's own files; some also those of Resurrection of Evil."""
        names = [] if game["folder"] == self.BASE else [*self._needs_of(self.BASE)]
        return names + (self._needs_of("d3xp") if game.get("expansion") else []) + game["files"]

    def whole(self, game):
        return self._data_of(game["folder"])

    def _data_of(self, folder):
        there = next((d for d in self._listdir() if d.lower() == folder.lower()), folder)
        return [f for f in self._walk(there) if not self.OWN.match(f.rpartition("/")[2]) and not self.KEPT.match(f.partition("/")[2])]

    def _found_games(self):
        out, own = [], {g["folder"] for g in self.spec["games"]}
        for folder in self._listdir():
            low = folder.lower()
            packs = [n for k, n in self.files.items() if k.startswith(low + "/")]
            if low in own or not packs:
                continue
            known = self.spec["mods"].get(low, {})
            out.append({"id": "folder:" + folder, "title": known.get("title", folder), "group": "found", "folder": folder, "files": packs[:1],
                        "mods": [], "art": "", "expansion": known.get("expansion", False), "alone": known.get("alone", False),
                        "note": known.get("note") or "Doom3Quest has support for this one, but it hasn't been tried on the Frame yet." if known else
                                "A mod folder on your Frame. Doom3Quest runs it with its own game code, so a mod that changes "
                                "the rules may not play as intended."})
        return out

    def sets(self):
        return [(g["title"], self._data_of(g["folder"])) for g in self.spec["games"]] \
            + [(f"Mod: {g['title']}", self._data_of(g["folder"])) for g in self._found_games()]

    def command(self, game, settings):
        self._check(game)
        folder = game["folder"]
        if folder == self.BASE:
            return self.spec["program"]
        if not re.fullmatch(r"[\w-]+", folder, re.ASCII):
            raise PortError(f"Doom3Quest can't load a folder named {folder}. Rename it with only letters, digits, - and _.")
        args = [self.spec["program"], "+set", "fs_game", folder]
        if folder != "d3xp" and not game.get("alone"):  # as the mod menu in the game does
            args += ["+set", "fs_game_base", "d3xp"]
        return self._join(args)


class Quake2Port(Port):
    """Quake2Quest: one game, straight in the port's folder: numbered PAK files, films in video and the soundtrack in music.

    The port puts the demo, pak99.pak and its settings back when they are missing. It takes no options for sharpness or smooth edges.
    """

    PAK = re.compile(r"pak\d?\d\.pak$", re.I)
    OWN = "pak99.pak"

    def _index(self):
        films = [f for f in self._walk("video") if f.lower().endswith(".cin")]
        music = [f for f in self._walk("music") if f.lower().endswith(".ogg")]
        return {f.lower(): f for f in [n for n in self._listdir() if self.PAK.match(n) and n.lower() != self.OWN] + films + music}

    def is_demo(self):
        name = self.resolve("pak0.pak")
        try:
            return bool(name) and (self.data / name).stat().st_size == self.spec["demo_size"]
        except OSError:
            return False

    def note(self, game):
        return game["without_it"] if self.is_demo() else game["note"]

    def _main(self):
        paks = {k["file"] for k in self.spec["paks"]}
        return [v for k, v in self.files.items() if k in paks or k.startswith("video/")]

    def whole(self, game):
        return self._main()

    def sets(self):
        main = self._main()
        music = [v for k, v in self.files.items() if k.startswith("music/")]
        return [("Quake II", main), ("Quake II soundtrack", music)] \
            + [(f"Add-on: {v}", [v]) for v in self.files.values() if v not in main and v not in music]

    def command(self, game, settings):
        self._check(game)
        return self.spec["program"]


class RtcwPort(Port):
    """RTCWQuest: one game, all of it PK3 files in Main. The port puts the demo's pak0.pk3 and its own files back when they
    are missing, and reads no options for sharpness or smooth edges."""

    def _index(self):
        return {f"main/{n.lower()}": f"Main/{n}" for n in self._listdir("Main") if n.lower().endswith(".pk3") and n.lower() not in self.spec["own"]}

    def is_demo(self):
        name = self.resolve("Main/pak0.pk3")
        try:
            return bool(name) and (self.data / name).stat().st_size == self.spec["demo_size"]
        except OSError:
            return False

    def needs(self, game):
        """The sounds and texts of the full game are in sp_pak1.pk3; the demo has them in its only file."""
        return game["files"] if self.is_demo() else [*game["files"], "Main/sp_pak1.pk3"]

    def note(self, game):
        if self.is_demo():
            return game["without_it"]
        gone = [n for n in self.spec["sizes"] if not self.resolve(f"Main/{n}")]
        if gone and not game["missing"]:
            return f"Files of the last patch are missing: {', '.join(gone)}. Import the Main folder of an updated game."
        return game["note"]

    def _main(self):
        own = {"main/pak0.pk3", *(f"main/{n}" for n in self.spec["sizes"])}
        return [v for k, v in self.files.items() if k in own]

    def whole(self, game):
        return self._main()

    def sets(self):
        main = self._main()
        return [("Return to Castle Wolfenstein", main)] + [(f"Add-on: {v.split('/')[1]}", [v]) for v in self.files.values() if v not in main]

    def command(self, game, settings):
        self._check(game)
        return self.spec["program"]


class PreyPort(Port):
    """PreyVR: one game, all of it PK4 files in preybase. The port reads no command line, so none is written.

    It puts its bonus maps and its own files back when they are missing, and the demo as long as the full game isn't there.
    """

    DEMO = "preybase/demo00.pk4"
    GAME = re.compile(r"(pak|game)0\d\d?\.pk4$", re.I)

    def own(self, name):
        return bool(re.match(r"(vr_support\w*|demo0\d)\.pk4$", name, re.I)) or name.lower() in self.spec["own"]

    def _index(self):
        return {f"preybase/{n}".lower(): f"preybase/{n}" for n in self._listdir("preybase") if n.lower().endswith(".pk4")}

    def is_demo(self):
        return bool(self.resolve(self.DEMO)) and not self.resolve("preybase/pak000.pk4")

    def needs(self, game):
        return [self.DEMO] if self.is_demo() else game["files"]

    def note(self, game):
        return game["without_it"] if self.is_demo() else game["note"]

    def _main(self):
        return [v for v in self.files.values() if self.GAME.match(v.split("/")[1])]

    def whole(self, game):
        return self._main()

    def sets(self):
        main = self._main()
        return [("Prey (2006)", main)] + [(f"Add-on: {v.split('/')[1]}", [v]) for v in self.files.values()
                                          if v not in main and not self.own(v.split("/")[1])]

    def command(self, game, settings):
        self._check(game)
        return ""

    def activate(self, command):
        if not self.installed:
            raise PortError(f"{self.title} isn't installed on this Frame.")


STYLES = {"doom": DoomPort, "quake": QuakePort, "quake2": Quake2Port, "quake3": Quake3Port, "jedi": JediPort, "raze": RazePort, "goldsrc": GoldSrcPort,
          "doom3": Doom3Port, "rtcw": RtcwPort, "prey": PreyPort}


class State:
    """The player's choices, kept outside the port so reinstalling a port doesn't lose them."""

    def __init__(self, path):
        self.path = Path(path)
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        d = d if isinstance(d, dict) else {}
        self.port = d.get("port") if isinstance(d.get("port"), str) else ""  # the one shown last
        self.games = d.get("games") if isinstance(d.get("games"), dict) else {}
        self.recent = d.get("recent") if isinstance(d.get("recent"), list) else []

    def save(self):
        write_atomic(self.path, json.dumps({"port": self.port, "games": self.games, "recent": self.recent}, indent=1))

    def _key(self, port, game):
        return f"{port.id}/{game['id']}"

    def settings(self, port, game):
        saved = self.games.get(self._key(port, game), {})
        out = {**port.spec["defaults"], "mods": list(game["mods"])}
        out.update({k: saved[k] for k in out if k in saved})
        return out

    def change(self, port, game, **values):
        self.games.setdefault(self._key(port, game), {}).update(values)
        self.save()

    def reset(self, port, game):
        fav = self.favourite(port, game)
        self.games.pop(self._key(port, game), None)
        if fav:
            self.games[self._key(port, game)] = {"favourite": True}
        self.save()

    def customised(self, port, game):
        return bool(set(self.games.get(self._key(port, game), {})) - {"favourite"})

    def favourite(self, port, game):
        return bool(self.games.get(self._key(port, game), {}).get("favourite"))

    def played(self, port, game):
        key = self._key(port, game)
        self.recent = [key] + [k for k in self.recent if k != key][:23]
        self.save()

    def recent_rank(self, port, game):
        key = self._key(port, game)
        return self.recent.index(key) if key in self.recent else None
