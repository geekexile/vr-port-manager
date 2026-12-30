"""A port (QuestZDoom, QuakeQuest, RazeXR): its catalogue, its files on the Frame and its command line.

Everything specific to one port lives in ports/<id>.json. No Qt in here, so all of it can be tested anywhere.
"""
import json
import os
import re
import stat
import tempfile
from pathlib import Path

GAME_EXT = {".wad", ".pk3", ".pk7", ".ipk3", ".ipk7", ".zip"}
MAX_ARGS = 250  # the engine allocates 255 argv slots and doesn't check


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
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o664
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

    def sets(self):
        """[(title, [files])]: what can be removed, in portions that make sense to a player."""
        raise NotImplementedError

    def _walk(self, folder):
        return [Path(at, n).relative_to(self.data).as_posix() for at, _, names in os.walk(self.data / folder) for n in sorted(names)]

    def mods_for(self, game):
        return []

    def note(self, game):
        return game["note"]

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
        return [game["iwad"], *game["files"]]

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

    def mods_for(self, game):
        """Mods to offer for a game: the ones made for it first, then every file nobody knows."""
        defaults = {m.lower() for m in game["mods"]}
        out = []
        for m in self.spec["mods"]:
            path = m["file"].lower()
            if path in defaults or "any" in m["for"] or game["family"] in m["for"]:
                out.append({**m, "present": bool(self.resolve(path))})
        used = self._claimed()
        for key, name in self.files.items():
            if key.startswith("mods/") and key not in used:
                out.append({"file": name, "title": Path(name).name, "kind": "Your other files", "for": ["any"],
                            "present": True})
        return [m for m in out if m["present"] or m["file"].lower() in defaults]

    def load_order(self, chosen):
        """Catalogue order, with unknown files after the known mods and before the tools (laser sight, cheats)."""
        rank = {m["file"].lower(): i for i, m in enumerate(self.spec["mods"])}
        tools = {t.lower() for t in self.spec["default_tools"]}
        return sorted(chosen, key=lambda f: (f.lower() in tools, rank.get(f.lower(), 9999), f.lower()))

    def command(self, game, settings):
        self._check(game)
        mods = [self.resolve(m) for m in self.load_order(settings["mods"])]
        args = [self.spec["program"], "--supersampling", f"{settings['supersampling']:g}",
                "--msaa", str(settings["msaa"])]
        args += ["-iwad", self.resolve(game["iwad"])]
        files = [self.resolve(f) for f in game["files"]] + [m for m in mods if m]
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
        out = [(titles.get(key, name), [name]) for key, name in self.files.items()
               if key.split("/")[0] in known and key.endswith((".pak", ".pk3"))]
        for folder in dict.fromkeys(k.split("/")[0] for k in self.files if k.split("/")[0] not in known):
            # saved games and settings stay
            out.append((f"Quake mod: {folder}", [f for f in self._walk(folder) if not f.lower().endswith((".sav", ".cfg", ".txt"))]))
        return out

    def _found_games(self):
        known = {self.BASE} | {f.split("/")[0] for g in self.spec["games"] for f in g["files"]}
        out = []
        for folder in dict.fromkeys(key.split("/")[0] for key in self.files):
            if folder in known:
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


STYLES = {"doom": DoomPort, "quake": QuakePort, "raze": RazePort}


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
