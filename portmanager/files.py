"""Data files: what a file is, where it belongs, whether it is complete, and moving it there. No Qt in here.

You copy anything into the drop folder. Files are recognized by what is in them where possible, because names repeat:
every Quake game calls its data pak0.pak. Importing never overwrites or deletes: a file that is in the way goes to
the drop folder's Replaced folder, a finished zip to Imported.
"""
import fnmatch
import io
import os
import re
import shutil
import struct
import time
import zipfile
import zlib
from pathlib import Path, PurePosixPath

from .port import PortError, liblist, on_disk, single_player_maps

DONE, REPLACED = "Imported", "Replaced"
PART = ".vrpm-part"
PROGRAMS = {".exe", ".dll", ".com", ".bat", ".cmd", ".msi", ".lnk"}
DOOM_ARCHIVES = {".pk3", ".ipk3", ".zip", ".pk7", ".ipk7"}
QUAKE2_TRACK = re.compile(r"(?:track)?(0[2-9]|1\d|2[01])\.ogg$")
QUAKE3_BSP = b"IBSP\x2e\0\0\0"  # Return to Castle Wolfenstein and Jedi Knight have other numbers here
QUAKE3_SIGN = re.compile(r"^(scripts/([^/]+\.(shader|arena|bot)|arenas\.txt|bots\.txt)$|vm/[^/]+\.qvm$|levelshots/.|botfiles/.|gfx/2d/."
                         r"|sound/feedback/.|models/(players|weapons2|powerups)/.+\.(md3|skin)$)")
OTHER_GAME = re.compile(r"(^(progs\.dat$|ext_data/|z?mapinfo|decorate|zscript|gldefs|modeldef|sndinfo))|(\.gl[am]$)")
JEDI_BSP = b"RBSP\1\0\0\0"
JEDI_SIGN = re.compile(r"^(models/.+\.glm|strip/.+\.sp|strings/.+\.str|ext_data/.+\.(sab|npc|veh)|effects/.+\.efx)$")
# what only one of the two games has
JEDI_MARKS = {"JK2": re.compile(r"^(strip/.+\.sp|maps/kejim_post\.bsp|vm/jk2mpgame\.qvm)$"),
              "JK3": re.compile(r"^(strings/.+\.str|ext_data/(sabers|npcs|vehicles)/.+|maps/academy1\.bsp|jampgamex86\.dll|ui/jamp/.+)$")}
JEDI_FOLDER = {"JK2": re.compile(r"jk2|jko|jedi ?(knight ii|outcast)|outcast", re.I),
               "JK3": re.compile(r"jk3|jka|jedi ?academy|academy", re.I)}
GOLDSRC_CHECKED = {".bsp", ".wad", ".pak"}
# parts of a Half-Life folder that are for the PC, belong to the player, or are made by the port itself
GOLDSRC_SKIP = re.compile(r"^((cl_dlls|dlls|hw|save|screenshots|controller_configs)/.+|(config|autoexec|userconfig|controller|joystick|keyboard|video"
                          r"|opengl|gamesettings)\.cfg|[^/]+\.(dem|tmp|bak)|\.xash_id|commands\.lst|media/startupvids\.txt)$")
RTCW_ONLINE = re.compile(r"mp_(bin|pak\d+|pakmaps\d+)\.pk3$")
RTCW_MAP = re.compile(r"maps/[^/]+\.ai$")  # every single-player map has one, and no other game does
DOOM_LUMP = re.compile(r"^(z?mapinfo|umapinfo|decorate|zscript|gldefs|modeldef|sndinfo|menudef|cvarinfo|animdefs|keyconf|loadacs)"
                       r"([./]|$)|^(sprites|flats|patches|voxels|acs)/", re.I)


# ---- reading the formats ----

class Broken(Exception):
    """The file is cut off or damaged."""


UNREADABLE = (Broken, zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, OSError)


def wad_lumps(f, size):
    """(b"IWAD" or b"PWAD", [lump names]); None when it isn't a Doom WAD."""
    head = f.read(12)
    if head[:4] not in (b"IWAD", b"PWAD"):
        return None
    count, start = struct.unpack("<ii", head[4:].ljust(8, b"\0"))
    if len(head) < 12 or count < 0 or start < 0 or start + count * 16 > size:
        raise Broken
    f.seek(start)
    table = f.read(count * 16)
    return head[:4], [table[i + 8:i + 16].split(b"\0")[0].decode("latin1").upper() for i in range(0, len(table), 16)]


def pak_names(f, size):
    """{name: (offset, size)} of a Quake PAK; None when it isn't one."""
    head = f.read(12)
    if head[:4] != b"PACK":
        return None
    start, length = struct.unpack("<ii", head[4:].ljust(8, b"\0"))
    if len(head) < 12 or start < 0 or length < 0 or start + length > size:
        raise Broken
    f.seek(start)
    table, out = f.read(length), {}
    for i in range(0, len(table) - 63, 64):
        at, n = struct.unpack("<ii", table[i + 56:i + 64])
        if at < 0 or n < 0 or at + n > size:
            raise Broken
        out[table[i:i + 56].split(b"\0")[0].decode("latin1").lower()] = (at, n)
    return out


def goldsrc_whole(ext, f, size):
    """Raises Broken when a file of a Half-Life game isn't what its name says, or is shorter than its own table says."""
    if ext == ".pak":
        if pak_names(f, size) is None:
            raise Broken
    elif ext == ".wad":
        head = f.read(12).ljust(12, b"\0")
        count, start = struct.unpack("<ii", head[4:])
        if head[:4] not in (b"WAD3", b"WAD2") or count < 0 or start < 0 or start + count * 32 > size:
            raise Broken
    elif ext == ".bsp":
        head = f.read(124)
        if len(head) < 124 or head[:4] != b"\x1e\0\0\0":
            raise Broken
        parts = struct.unpack("<30i", head[4:])
        if any(at < 0 or n < 0 or at + n > size for at, n in zip(parts[::2], parts[1::2])):
            raise Broken


def grp_whole(f, size):
    """Raises Broken when a Build engine GRP is shorter than its own table says."""
    head = f.read(16)
    if head[:12] != b"KenSilverman":
        return
    count = struct.unpack("<I", head[12:].ljust(4, b"\0"))[0]
    table = f.read(count * 16) if count < 1 << 20 else b""
    if len(table) < count * 16 or 16 + len(table) + sum(struct.unpack("<I", table[i + 12:i + 16])[0]
                                                        for i in range(0, len(table), 16)) > size:
        raise Broken


def zip_names(f):
    try:
        with zipfile.ZipFile(f) as z:
            return [i.filename for i in z.infolist() if not i.is_dir()]
    except (zipfile.BadZipFile, OSError, ValueError, RuntimeError, NotImplementedError) as exc:
        raise Broken from exc


def archive_names(f, size):
    """The names in a mod archive, or None when they can't be listed. The engine goes by content, so a .pk3 may well
    be a 7-Zip file or a WAD."""
    head = f.read(32)
    f.seek(0)
    if head[:6] == b"7z\xbc\xaf\x27\x1c":
        start, length = struct.unpack("<QQ", head[12:28].ljust(16, b"\0"))
        if 32 + start + length > size:
            raise Broken
        return None
    if head[:4] in (b"IWAD", b"PWAD"):
        wad_lumps(f, size)
        return None
    return zip_names(f)


def for_rerelease(f, pak):
    """The 2021 re-release's game code asks its own engine to translate texts; older engines show the codes."""
    if "progs.dat" not in pak:
        return False
    at, n = pak["progs.dat"]
    f.seek(at)
    return b"$qc_" in f.read(n)


def quake_maps(f, pak):
    """Whether a PAK has maps for Quake itself: Quake II and Half-Life use PAK files too, with other maps."""
    for name, (at, n) in pak.items():
        if name.startswith("maps/") and name.endswith(".bsp") and n >= 4:
            f.seek(at)
            return f.read(4) in (b"\x1d\0\0\0", b"BSP2", b"2PSB")
    return False


def quake3_names(f):
    """The lower-case names in a PK3 for Quake III, or None when it belongs to another game."""
    try:
        with zipfile.ZipFile(f) as z:
            inside = [i for i in z.infolist() if not i.is_dir()]
            names = [i.filename.lower() for i in inside]
            if any(OTHER_GAME.search(n) for n in names):
                return None
            for i, n in zip(inside, names):
                if n.startswith("maps/") and n.endswith(".bsp"):
                    with z.open(i) as b:
                        return names if b.read(8) == QUAKE3_BSP else None
    except (*UNREADABLE, ValueError) as exc:
        raise Broken from exc
    return names if any(QUAKE3_SIGN.match(n) for n in names) else None


def jedi_names(f):
    """(the lower-case names in a PK3, whether they are surely for Jedi Outcast or Jedi Academy)"""
    try:
        with zipfile.ZipFile(f) as z:
            inside = [i for i in z.infolist() if not i.is_dir()]
            names = [i.filename.lower() for i in inside]
            for i, n in zip(inside, names):
                if n.startswith("maps/") and n.endswith(".bsp"):
                    with z.open(i) as b:
                        return names, b.read(8) == JEDI_BSP
    except (*UNREADABLE, ValueError) as exc:
        raise Broken from exc
    return names, any(JEDI_SIGN.match(n) for n in names)


def jedi_game(names):
    """"JK2", "JK3", or None when both could use it."""
    fits = [g for g, mark in JEDI_MARKS.items() if any(mark.match(n) for n in names)]
    return fits[0] if len(fits) == 1 else None


# ---- where files come from ----

TAIL = 1 << 20
_tails = {}  # the last part of big files inside zips, kept from one look at the drop folder to the next


class Member(io.RawIOBase):
    """A file inside a zip. Archives and WADs have their list of contents at the end, and going there means unpacking
    everything before it. That happens once; after that the end comes from memory."""

    def __init__(self, f, size, key):
        self.f, self.size, self.key, self.pos, self.start = f, size, key, 0, max(0, size - TAIL)

    def readable(self):
        return True

    def seekable(self):
        return True

    def seek(self, offset, whence=os.SEEK_SET):
        self.pos = max(0, offset + (0, self.pos, self.size)[whence])
        return self.pos

    def readinto(self, buffer):
        tail = _tails.get(self.key)
        if self.pos >= self.start and (tail is not None or self.f.tell() != self.pos):
            if tail is None:
                self.f.seek(self.start)
                tail = _tails[self.key] = self.f.read()
            data = tail[self.pos - self.start:][:len(buffer)]
        else:
            if self.f.tell() != self.pos:
                self.f.seek(self.pos)
            data = self.f.read(len(buffer))
        buffer[:len(data)] = data
        self.pos += len(data)
        return len(data)

    def close(self):
        self.f.close()
        super().close()


class Source:
    """One file in the drop folder, or one file inside a zip there."""

    def __init__(self, rel, size, path, member=None):
        self.rel, self.size, self.path, self.member = PurePosixPath(rel), size, Path(path), member
        self.name = self.rel.name
        self.low = self.name.lower()
        self.ext = self.rel.suffix.lower()

    def open(self):
        if self.member is None:
            return open(self.path, "rb")
        z = zipfile.ZipFile(self.path)
        f = z.open(self.member)
        z.close()  # the member keeps the file open for as long as it needs it
        st = self.path.stat()
        return io.BufferedReader(Member(f, self.size, (str(self.path), st.st_mtime_ns, st.st_size, self.member)))


_same = set()  # pairs found or made equal, so that big files aren't compared again on every look


def _pair(source, target):
    a, b = source.path.stat(), target.stat()
    return str(source.path), a.st_mtime_ns, a.st_size, source.member, str(target), b.st_mtime_ns, b.st_size


def same(source, target):
    try:
        if target.stat().st_size != source.size:
            return False
        pair = _pair(source, target)
        if pair in _same:
            return True
        with source.open() as a, open(target, "rb") as b:
            while True:
                x, y = a.read(1 << 20), b.read(1 << 20)
                if x != y:
                    return False
                if not x:
                    _same.add(pair)
                    return True
    except UNREADABLE:
        return False


class Item:
    """Something recognized in the drop folder. Without `problem` it can be imported."""

    def __init__(self, port, title, moves, problem="", archive=None):
        self.port, self.title, self.moves, self.problem, self.archive = port, title, moves, problem, archive
        self.size = sum(s.size for s, _ in moves)
        self.state = "problem" if problem else "new"
        if not problem and not port.installed:
            self.state, self.problem = "problem", f"{port.title} isn't installed on this Frame."
        if self.state == "new":
            there = [(s, on_disk(port.data, d)) for s, d in moves]
            there = [(s, t) for s, t in there if t.exists()]
            changed = [t for s, t in there if not same(s, t)]
            self.state = "replaces" if changed else "have" if len(there) == len(moves) else "new"

    @property
    def id(self):
        s, dest = self.moves[0]
        return f"{self.port.id}|{s.path}|{s.member or ''}|{dest}"


class Pile:
    """The files recognized together: everything loose in the drop folder, or everything in one zip."""

    def __init__(self, sources, name="", archive=None):
        self.left = {s.rel: s for s in sources}
        self.name, self.archive = name, archive
        self.items = []

    def folders(self):
        return sorted({r.parent for r in self.left}, key=lambda p: (len(p.parts), str(p)))

    def within(self, folder):
        return [s for s in self.left.values() if s.rel.parent == folder]

    def below(self, folder):
        return [s for s in self.left.values() if folder in s.rel.parents]

    def take(self, port, title, moves, problem=""):
        for s, _ in moves:
            self.left.pop(s.rel, None)
        self.items.append(Item(port, title, moves, problem, self.archive))


# ---- recognizing, one function per style of port ----

def find_quake(port, pile):
    known = port.spec["paks"]
    for folder in pile.folders():
        mod = any(s.low == "progs.dat" for s in pile.within(folder))
        for s in pile.within(folder):
            if s.ext != ".pak":
                continue
            try:
                with s.open() as f:
                    pak = pak_names(f, s.size)
                    rerelease = bool(pak) and for_rerelease(f, pak)
                    maps = bool(pak) and quake_maps(f, pak)
            except UNREADABLE:
                pile.take(port, s.name, [(s, s.name)], "This file is damaged or incomplete. Copy it again.")
                continue
            if not pak:
                continue
            hit = next((k for k in known if all(n in pak for n in k["has"]) and not any(n in pak for n in k["not"])), None)
            if rerelease or not hit and "maps/e1m1.bsp" in pak and "maps/e2m1.bsp" in pak:
                pile.take(port, str(s.rel), [(s, s.name)], "This is from the 2021 re-release of Quake. QuakeQuest needs the original game's files.")
            elif hit:
                pile.take(port, hit["title"], [(s, hit["file"])])
            else:
                mod = mod or "progs.dat" in pak or maps
        name = folder.name or pile.name
        if mod and name and name.lower() not in {k["file"].split("/")[0] for k in known}:
            name = re.sub(r"[.:\\\"]", "_", name)  # QuakeQuest stops with an error on these
            files = [s for s in pile.below(folder) if s.ext not in PROGRAMS]
            if files:
                pile.take(port, f"Quake mod: {name}", [(s, f"{name}/{s.rel.relative_to(folder)}") for s in files])


def find_quake3(port, pile):
    paks = {k["file"].split("/")[1]: k["size"] for k in port.spec["paks"]}
    for folder in pile.folders():
        name = folder.name or pile.name
        packs = {}
        for s in pile.within(folder):
            if s.ext != ".pk3" or s.low in port.spec["own"]:
                continue
            try:
                with s.open() as f:
                    names = quake3_names(f)
            except UNREADABLE:
                if s.low in paks or name.lower() in port.spec["folders"]:
                    pile.take(port, s.name, [(s, s.name)], "This file is damaged or incomplete. Copy it again.")
                continue
            if names:
                packs[s] = names
        if name.lower() == "missionpack" or any("maps/mpteam1.bsp" in n for n in packs.values()):
            if packs:
                pile.take(port, "Team Arena", [(s, f"missionpack/{s.low if s.low in paks else s.name}") for s in packs])
            continue
        game = [s for s, n in packs.items() if s.low in paks and (s.size == paks[s.low] or s.low == "pak0.pk3" and "maps/q3ctf1.bsp" in n)]
        if game:
            whole = any(s.low == "pak0.pk3" for s in game)
            pile.take(port, "Quake III Arena" if whole else "Quake III Arena, 1.32 patch", [(s, f"baseq3/{s.low}") for s in game])
        rest = {s: n for s, n in packs.items() if s not in game}
        if rest and name and name.lower() != "baseq3" and not game and (
                any(s.low == "description.txt" for s in pile.within(folder)) or any(re.match(r"vm/.+\.qvm$", x) for n in rest.values() for x in n)):
            name = re.sub(r"[\"\\/:]", "_", name)
            files = [s for s in pile.below(folder) if s.ext not in PROGRAMS]
            pile.take(port, f"Quake III mod: {name}", [(s, f"{name}/{s.rel.relative_to(folder)}") for s in files])
            continue
        for s in rest:
            if s.low == "pak0.pk3":
                pile.take(port, str(s.rel), [(s, s.name)], "This isn't the pak0.pk3 of the full game. Quake3Quest already has the demo.")
            elif s.low in paks:
                pile.take(port, str(s.rel), [(s, s.name)], "This isn't Quake III's own file of that name. If it is from Team Arena, copy its "
                                                           "whole missionpack folder.")
            else:
                pile.take(port, s.name, [(s, f"baseq3/{s.name}")])


def for_doom(source):
    """Doom mods can have a gameinfo.txt as well. Theirs has "name = value" lines."""
    try:
        with source.open() as f:
            return bool(re.search(rb"(?im)^\s*(iwad|load|startup\w+)\s*=", f.read(1 << 16)))
    except UNREADABLE:
        return False


def find_goldsrc(port, pile):
    """Whole game folders: told apart by their first map, loose or in pak0.pak, because a folder may have any name."""
    first = {f"maps/{g['first_map']}.bsp": g for g in port.spec["games"]}
    for folder in pile.folders():
        inside = {s.low: s for s in pile.within(folder)}
        info, pak = inside.get("liblist.gam") or inside.get("gameinfo.txt"), inside.get("pak0.pak")
        if info and info.low == "gameinfo.txt" and for_doom(info):
            info = None
        maps = {f"maps/{s.low}" for f in pile.folders() if f.parent == folder and f.name.lower() == "maps" for s in pile.within(f)}
        if not info and not pak and not maps & set(first):
            continue
        broken = False
        if pak:
            try:
                with pak.open() as f:
                    maps |= set(pak_names(f, pak.size) or [])
            except UNREADABLE:
                broken = bool(info)
        game = next((g for m, g in first.items() if m in maps), None)
        if not game and not info:
            continue
        name = folder.name or pile.name
        about = {}
        if info:
            try:
                with info.open() as f:
                    about = liblist(f.read(1 << 16).decode("utf-8", "replace"))
            except UNREADABLE:
                broken = True
        called = (about.get("game") or about.get("title") or "").strip()
        if game and called and name.lower() != game["folder"] and not called.lower().endswith(game["calls_itself"].lower()):
            game = None  # a mod that brings its own version of the first map
        known = port.spec["mods"].get(name.lower())
        title = game["title"] if game else known["title"] if known else called or name
        files = [(s, str(s.rel.relative_to(folder))) for s in pile.below(folder)]
        files = [(s, r) for s, r in files if s.ext not in PROGRAMS | {".so", ".dylib"} and not GOLDSRC_SKIP.match(r.lower())]
        if not files:
            continue
        code = re.split(r"[\\/]", about.get("gamedll", ""))[-1].lower()
        problem = ""
        if broken:
            problem = "This game's files are damaged or incomplete. Copy them again."
        elif not game and not known and code not in ("", "hl.dll"):
            problem = "This has game code of its own, which only works on a PC. Lambda1VR can't play it."
        elif not name and not game:
            problem = "Put this mod in a folder with its name."
        to = game["folder"] if game else known["folder"] if known else re.sub(r"[^A-Za-z0-9_-]", "_", name)
        pile.take(port, title if game else f"Half-Life mod: {title}", [(s, f"{to}/{r}") for s, r in files], problem)


def find_jedi(port, pile):
    titles = {g["top"]: g["title"] for g in port.spec["games"]}
    mods = {key.split("/")[1]: key.split("/")[0].upper() for key in port.spec["mods"]}
    there = {f.rpartition("/")[2].lower(): f for f in port.mod_folders()}
    for folder in pile.folders():
        name = folder.name or pile.name
        path = f"{pile.name}/{folder}"
        hint = next((g for part in reversed(path.split("/")) for g, r in JEDI_FOLDER.items() if r.search(part)), None)
        packs, games = {}, set()
        for s in pile.within(folder):
            if s.ext != ".pk3" or s.low in port.spec["own"]:
                continue
            try:
                with s.open() as f:
                    names, sure = jedi_names(f)
            except UNREADABLE:
                if hint or re.fullmatch(r"assets[0-5]\.pk3", s.low):
                    pile.take(port, s.name, [(s, s.name)], "This file is damaged or incomplete. Copy it again.")
                continue
            if sure or hint and not any(n.startswith("maps/") for n in names) or name.lower() in mods:
                packs[s] = names
                games.add(jedi_game(names))
        games.discard(None)
        # a folder is a mod when it is known as one, or has maps without being a game's own folder
        maps = any(single_player_maps(n) for n in packs.values())
        if packs and name.lower() != "base" and (name.lower() in mods or maps and not any(re.fullmatch(r"assets\d\.pk3", s.low) for s in packs)):
            top = mods.get(name.lower()) or (games.pop() if len(games) == 1 else hint)
            title = name or next(s for s, n in packs.items() if single_player_maps(n)).rel.stem
            if not top:
                pile.take(port, title, [(s, s.name) for s in packs], "This works in only one of the two games. Put it in a folder "
                                                                    "named Jedi Outcast or Jedi Academy.")
                continue
            title = re.sub(r"[\"\\/:]", "_", title)
            root = there.get(title.lower(), f"{top}/{title}")
            whole = [s for s in pile.below(folder) if s.ext not in PROGRAMS] if name else list(packs)
            known = port.spec["mods"].get(f"{top}/{title}".lower(), {})
            pile.take(port, f"Mod: {known.get('title', title)}", [(s, f"{root}/{s.rel.relative_to(folder)}") for s in whole])
            continue
        assets = {}
        for s, names in packs.items():
            top = jedi_game(names) or hint
            if not top:
                pile.take(port, s.name, [(s, s.name)], "This could be for either game. Put it in a folder named Jedi Outcast or Jedi Academy.")
            elif re.fullmatch(r"assets[0-5]\.pk3", s.low):
                assets.setdefault(top, []).append(s)
            else:
                pile.take(port, f"{port.spec['addons'].get(s.low, s.name)} ({titles[top]})", [(s, f"{top}/base/{s.name}")])
        for top, own in assets.items():
            pile.take(port, titles[top], [(s, f"{top}/base/{s.low}") for s in own])


def find_raze(port, pile):
    for folder in pile.folders():
        for rule in port.spec["imports"]:
            here = {s.low: s for s in pile.within(folder)}
            main = here.get(rule["main"].lower())
            if not main or any(n.lower() in here for n in rule.get("unless", [])) \
                    or rule.get("with") and rule["with"].lower() not in here:
                continue
            if "size" in rule and main.size != rule["size"]:
                continue
            files = [main]
            for s in pile.below(folder):
                rel = str(s.rel.relative_to(folder)).lower()
                if s is not main and any(rel.count("/") == p.count("/") and fnmatch.fnmatchcase(rel, p)
                                         for p in rule.get("bring", [])):
                    files.append(s)
            problem = ""
            try:
                with main.open() as f:
                    grp_whole(f, main.size)
            except UNREADABLE:
                problem = "This file is damaged or incomplete. Copy it again."
            moves = []
            for s in files:
                rel = str(s.rel.relative_to(folder))
                moves.append((s, f"{rule['to']}/{rel.upper() if rule.get('upper') else rel}"))
            pile.take(port, rule["title"], moves, problem)


def find_doom(port, pile):
    known = port.known_files()
    for s in list(pile.left.values()):
        if s.low in port.spec["skip"]:  # parts of PC engines and old versions that come along in downloads
            continue
        dest, kind = known.get(s.low), None
        try:
            if s.ext == ".wad":
                with s.open() as f:
                    wad = wad_lumps(f, s.size)
                if not wad:
                    continue
                kind = "wads" if wad[0] == b"IWAD" else "mods"
            elif s.ext in DOOM_ARCHIVES:
                with s.open() as f:
                    names = archive_names(f, s.size)
                if names is None and s.ext == ".zip" or names is not None and not dest and not any(DOOM_LUMP.match(n) for n in names):
                    continue
                kind = "wads" if s.ext in (".ipk3", ".ipk7") else "mods"
            else:
                continue
        except UNREADABLE:
            if dest or s.ext == ".wad":
                pile.take(port, s.name, [(s, s.name)], "This file is damaged or incomplete. Copy it again.")
            continue
        dest = dest or f"{kind}/{s.name}"
        pile.take(port, port.title_of(dest), [(s, dest)])


def doom3_game(port, names):
    """The game a pak000.pk4 belongs to, by its first map."""
    return next((g for g in port.spec["games"] if g.get("first_map") and f"maps/game/{g['first_map']}.map" in names), None)


def find_doom3(port, pile):
    games = {g["folder"]: g for g in port.spec["games"]}
    for folder in pile.folders():
        here = pile.within(folder)
        bfg = [s for s in here if s.low == "_common.resources"]
        if bfg:
            pile.take(port, "Doom 3 BFG Edition", [(s, s.name) for s in bfg], "Doom3Quest can't use the BFG Edition. It needs the original Doom 3.")
            continue
        name = folder.name or pile.name
        low = name.lower()
        packs = {}
        for s in here if low not in port.spec["not_ours"] else []:
            if s.ext != ".pk4" or port.OWN.match(s.low):
                continue
            try:
                with s.open() as f:
                    packs[s] = {n.lower() for n in zip_names(f)}
            except UNREADABLE:
                pile.take(port, s.name, [(s, s.name)], "This file is damaged or incomplete. Copy it again.")
        if not packs:
            continue
        first = next((n for s, n in packs.items() if s.low == "pak000.pk4"), None)
        game = doom3_game(port, first) if first else None
        if not game and any(s.low == "lm_pak.pk4" for s in packs):
            game = games["d3le"]
            packs = {s: n for s, n in packs.items() if not re.fullmatch(r"pak00\d\.pk4", s.low)}  # the port deletes these
        if game:
            pile.take(port, game["title"], [(s, f"{game['folder']}/{s.low}") for s in packs])
            continue
        loose = {}  # paks without their pak000.pk4, such as a patch: only when they are exactly the known ones
        for s in packs:
            to = next((k.split("/")[0] for k, size in port.spec["sizes"].items() if k.endswith("/" + s.low) and size == s.size), None)
            if to:
                loose.setdefault(to, []).append(s)
        for to, own in loose.items():
            pile.take(port, f"{games[to]['title']}, part of the files", [(s, f"{to}/{s.low}") for s in own])
        rest = [s for s in packs if not any(s in own for own in loose.values())]
        if not rest or loose or low in games or not name and first is not None:
            continue  # another game's files, such as Prey's, which has a base folder too
        known = port.spec["mods"].get(low)
        files = [s for s in (pile.below(folder) if name else rest) if s.ext not in PROGRAMS | {".so", ".dylib"} and not port.OWN.match(s.low)]
        problem = ""
        if not name:
            problem = "Put this mod in a folder with its name."
        elif not known and any("binary.conf" in packs[s] for s in rest):
            problem = "This has game code of its own, which only works on a PC. Doom3Quest can't play it."
        to = known["folder"] if known else re.sub(r"[^A-Za-z0-9_-]", "_", name)
        pile.take(port, f"Doom 3 mod: {known['title'] if known else name or rest[0].name}",
                  [(s, f"{to}/{s.rel.relative_to(folder)}") for s in files], problem)


def quake2_pak(known, pak, size):
    """Whether a PAK is this one of Quake II's own files."""
    return all(n in pak for n in known["has"]) and not any(n in pak for n in known["not"]) and known.get("size", size) == size


def find_quake2(port, pile):
    known, places = port.spec["paks"], set()
    for folder in pile.folders():
        name = (folder.name or pile.name).lower()
        home = name in ("baseq2", port.spec["folder"].lower())
        remaster, game, other = False, [], []
        for s in pile.within(folder):
            if s.ext != ".pak" or home and s.low == port.OWN:
                continue
            try:
                with s.open() as f:
                    pak = pak_names(f, s.size)
            except UNREADABLE:
                if home:
                    pile.take(port, s.name, [(s, s.name)], "This file is damaged or incomplete. Copy it again.")
                continue
            if not pak:
                continue
            hit = next((k for k in known if quake2_pak(k, pak, s.size)), None)
            no = next((r for r in port.spec["refused"] if r["has"] in pak), None)
            if hit:
                game.append((s, hit["file"]))
            elif no:
                remaster = remaster or no["has"] == "mapdb.json"
                pile.take(port, no["title"], [(s, s.name)], no["text"])
            elif home and s.low in {k["file"] for k in known}:
                pile.take(port, str(s.rel), [(s, s.name)], "This isn't Quake II's own file of that name.")
            elif home and port.PAK.match(s.low):
                other.append(s)
        if (home or game) and not remaster:
            game += [(s, f"video/{s.low}") for s in pile.within(folder / "video") if s.ext == ".cin"]
        if game:
            whole = any(d == "pak0.pak" for _, d in game)
            pile.take(port, "Quake II" if whole else "Quake II, part of the files", game)
        for s in other:
            pile.take(port, f"Quake II add-on: {s.name}", [(s, s.low)])
        if home or game or remaster:
            places |= {folder, folder.parent} if name == "baseq2" else {folder}
    # the soundtrack is in baseq2, or next to it; Quake's own has the same names, so it has to be one of these places
    for folder in pile.folders():
        if folder.name.lower() == "music" and folder.parent in places:
            tracks = [(s, QUAKE2_TRACK.match(s.low)) for s in pile.within(folder)]
            tracks = [(s, f"music/Track{m[1]}.ogg") for s, m in tracks if m]  # the engine asks for exactly this spelling
            if tracks:
                pile.take(port, "Quake II soundtrack", tracks)


def find_rtcw(port, pile):
    sizes, own = port.spec["sizes"], port.spec["own"]
    for folder in pile.folders():
        name = (folder.name or pile.name).lower()
        packs = {s: None for s in pile.within(folder) if s.ext == ".pk3"}
        for s in packs:
            try:
                with s.open() as f:
                    packs[s] = {n.lower() for n in zip_names(f)}
            except UNREADABLE:
                pass
        full = [s for s, n in packs.items() if n and {"maps/escape1.bsp", "maps/escape2.bsp"} <= n]
        # Medal of Honor and Call of Duty have a folder named main too
        home = bool(full) or name == port.spec["folder"].lower() or name == "main" and any(
            s.low in sizes or s.low in own or RTCW_ONLINE.match(s.low) for s in packs)
        game, online, ports_own = [(s, "Main/pak0.pk3") for s in full], [], []
        code = not home and any(re.match(r"(qagame|cgame|ui).*\.(dll|so)$", s.low) for s in pile.within(folder))
        for s, names in packs.items():
            if s in full:
                continue
            if names is None:
                if home or s.low in sizes:
                    pile.take(port, s.name, [(s, s.name)], "This file is damaged or incomplete. Copy it again.")
            elif s.low in sizes and (home or s.size == sizes[s.low]):
                game.append((s, f"Main/{s.low}"))  # other languages have other sizes
            elif home and s.low in own:
                ports_own.append((s, s.name))
            elif RTCW_ONLINE.match(s.low) and (home or s.low != "mp_bin.pk3"):
                online.append((s, s.name))
            elif {"maps/escape1.bsp", "maps/cutscene1.bsp"} <= names:
                pile.take(port, "Return to Castle Wolfenstein demo", [(s, s.name)],
                          "RTCWQuest brings the demo along itself. For the whole game it needs the Main folder of the full version.")
            elif home and s.low == "pak0.pk3":
                pile.take(port, str(s.rel), [(s, s.name)], "This isn't the pak0.pk3 of Return to Castle Wolfenstein.")
            elif home or any(RTCW_MAP.match(n) for n in names):
                pile.take(port, f"Wolfenstein add-on: {s.name}", [(s, f"Main/{s.name}")],
                          "This has game code of its own, which only works on a PC. RTCWQuest can't play it." if code else "")
        if game:
            pile.take(port, "Return to Castle Wolfenstein" if full else "Return to Castle Wolfenstein, part of the files", game)
        if online:
            pile.take(port, "Return to Castle Wolfenstein, multiplayer", online, "RTCWQuest only has the single-player game, so it doesn't need these.")
        if ports_own:
            pile.take(port, "RTCWQuest's own files", ports_own, "RTCWQuest brings these along itself.")


def find_prey(port, pile):
    sizes, homes = port.spec["sizes"], ("preybase", port.spec["folder"].lower())
    for folder in pile.folders():
        packs = {s: None for s in pile.within(folder) if s.ext == ".pk4"}
        for s in packs:
            try:
                with s.open() as f:
                    packs[s] = {n.lower() for n in zip_names(f)}
            except UNREADABLE:
                pass
        full = any(n and "maps/game/roadhouse.map" in n and s.low == "pak000.pk4" for s, n in packs.items())
        home = full or any(p.lower() in homes for p in (*folder.parts, pile.name))
        game, own = [], []
        for s, names in packs.items():
            if home and port.own(s.low):
                own.append((s, s.name))
            elif names is None:
                if home:
                    pile.take(port, s.name, [(s, s.name)], "This file is damaged or incomplete. Copy it again.")
            elif sizes.get(s.low) == s.size or full and port.GAME.match(s.low):
                game.append((s, f"preybase/{s.low}"))
            elif home and s.low == "pak000.pk4":
                pile.take(port, str(s.rel), [(s, s.name)], "This isn't the pak000.pk4 of Prey.")
            elif home:
                pile.take(port, f"Prey add-on: {s.name}", [(s, f"preybase/{s.name}")])
        if game:
            pile.take(port, "Prey (2006)" if full else "Prey (2006), part of the files", game)
        if own:
            pile.take(port, "PreyVR's own files", own, "PreyVR brings its demo and bonus maps along itself.")


FINDERS = {"quake": find_quake, "quake2": find_quake2, "quake3": find_quake3, "jedi": find_jedi, "raze": find_raze, "doom": find_doom,
           "goldsrc": find_goldsrc, "doom3": find_doom3, "rtcw": find_rtcw, "prey": find_prey}
# Half-Life first, as it takes whole folders. Doom last: it accepts every WAD and any mod that looks like its own.
ORDER = ["goldsrc", "prey", "doom3", "quake2", "quake", "rtcw", "jedi", "quake3", "raze", "doom"]


def _order(port):
    return ORDER.index(port.spec["style"])


class DropFolder:
    def __init__(self, path, settle=5, replaced=None):
        """replaced: where the folder with replaced files goes, if not in this one."""
        self.path, self.settle = Path(path), settle
        self.replaced = Path(replaced or path)

    def _walk(self):
        for folder, dirs, names in os.walk(self.path):
            here = Path(folder)
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (here == self.path and d in (DONE, REPLACED)))
            for n in sorted(names):
                p = here / n
                if not n.startswith(".") and p.is_file() and not p.is_symlink():
                    yield p

    def fingerprint(self):
        """Changes whenever the content of the folder does."""
        out = []
        for p in self._walk():
            try:
                st = p.stat()
                out.append((str(p), st.st_size, st.st_mtime_ns, st.st_ctime_ns))
            except OSError:
                pass
        return tuple(out)

    def arriving(self, fingerprint):
        newest = max((max(m, c) for *_, m, c in fingerprint), default=0)
        return time.time() - newest / 1e9 < self.settle

    def scan(self, ports, progress=lambda done, total: None):
        """(items, [names nobody recognizes])"""
        ports = sorted(ports, key=_order)
        sources = [self._source(p) for p in self._walk()]
        doom_files = {n for p in ports if p.spec["style"] == "doom" for n in p.known_files()}
        items, unknown = [], []
        zips = [s for s in sources if s.ext == ".zip" and s.low not in doom_files]
        here = {str(s.path) for s in zips}
        for key in [k for k in _tails if k[0] not in here]:
            del _tails[key]
        for n, s in enumerate(zips):
            progress(n, len(zips))
            pile = self._open_zip(s, ports)
            if pile:
                sources.remove(s)
                items += pile.items
        pile = Pile(sources)
        for port in ports:
            FINDERS[port.spec["style"]](port, pile)
        items += pile.items
        unknown += [str(r) for r in pile.left]
        taken = set()
        for i in items:  # the same file twice: the first one counts
            dests = {(i.port.id, d.lower()) for _, d in i.moves}
            if i.state != "problem" and dests & taken:
                i.state, i.problem = "problem", "The drop folder has more than one of these. Keep the one you want."
            elif i.state != "problem":
                taken |= dests
        return items, unknown

    def _source(self, path):
        return Source(path.relative_to(self.path).as_posix(), path.stat().st_size, path)

    def _open_zip(self, s, ports):
        """A zip that is itself a Doom mod stays whole; otherwise look for games in it."""
        try:
            with zipfile.ZipFile(s.path) as z:
                inside = [i for i in z.infolist() if not i.is_dir() and not i.flag_bits & 1]
        except (zipfile.BadZipFile, OSError, ValueError):
            return None
        if any(DOOM_LUMP.match(i.filename) for i in inside):
            return None
        safe = [i for i in inside if not i.filename.startswith("/") and "\\" not in i.filename and ":" not in i.filename
                and ".." not in PurePosixPath(i.filename).parts]
        pile = Pile([Source(i.filename, i.file_size, s.path, i.filename) for i in safe], s.rel.stem, s.path)
        for port in ports:
            FINDERS[port.spec["style"]](port, pile)
        return pile if pile.items else None

    # ---- importing ----

    def _aside(self, folder, rel):
        """A free name in Imported or Replaced."""
        target = (self.replaced if folder.startswith(REPLACED) else self.path) / folder / rel
        n = 1
        while target.exists():
            n += 1
            target = target.with_name(f"{Path(rel).stem} ({n}){Path(rel).suffix}")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def bring(self, item, ports, progress=lambda share: None):
        """Move an item to its port. Every file arrives whole or not at all; the rest stays in the drop folder."""
        if item.problem:
            raise PortError(item.problem)
        if item.state == "have" and item.archive and not item.archive.exists():
            return  # the last new file from this zip has already put it away
        port, done = item.port, 0
        targets = [(s, on_disk(port.data, d)) for s, d in item.moves]
        root = port.data.resolve()
        for _, t in targets:
            if root not in t.resolve().parents:
                raise PortError(f"{t.name} doesn't belong in {port.title}'s folder.")
        room = shutil.disk_usage(port.data).free
        if item.size > room - (1 << 28):
            raise PortError(f"There isn't enough room on the Frame for {item.title}.")
        for s, target in targets:
            if target.exists() and same(s, target):
                if s.member is None:
                    shutil.move(s.path, self._aside(DONE, s.rel))
            else:
                self._place(port, s, target)
            done += s.size
            progress(done / max(item.size, 1))
            if s.member is None:
                self._tidy(s.path.parent)
        port.rescan()
        if item.archive:
            again = self._open_zip(self._source(item.archive), sorted(ports, key=_order))  # only this one: the others didn't change
            if again and all(i.state == "have" for i in again.items):
                shutil.move(item.archive, self._aside(DONE, item.archive.relative_to(self.path)))

    def _place(self, port, s, target):
        for folder in reversed([p for p in target.parents if port.data in p.parents]):
            if not folder.exists():
                folder.mkdir()
                os.chmod(folder, 0o750)  # the ports run as the same user
        part = target.with_name(target.name + PART)
        try:
            with s.open() as a, open(part, "wb") as b:
                shutil.copyfileobj(a, b, 1 << 20)
            if part.stat().st_size != s.size:
                raise PortError(f"{s.name} couldn't be copied completely.")
            os.chmod(part, 0o640)
            if target.exists():
                shutil.move(target, self._aside(f"{REPLACED}/{port.title}", target.relative_to(port.data)))
            os.replace(part, target)
            _same.add(_pair(s, target))
        except (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError) as exc:
            raise PortError(f"{s.name} is damaged inside its zip. Copy the zip again.") from exc
        finally:
            part.unlink(missing_ok=True)
        if s.member is None:
            s.path.unlink()  # it is in its new place now

    def _tidy(self, folder):
        """Remove folders that importing left empty."""
        while folder != self.path and self.path in folder.parents:
            try:
                folder.rmdir()
            except OSError:
                return
            folder = folder.parent


# ---- checking ----

_crcs = {}


def crc(path):
    st = path.stat()
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key not in _crcs:
        value = 0
        with open(path, "rb") as f:
            while block := f.read(1 << 20):
                value = zlib.crc32(block, value)
        _crcs[key] = value
    return _crcs[key]


def check_file(port, name):
    """("ok" / "note" / "bad", text) for one of the port's files."""
    path = port.data / name
    if port.spec["style"] == "goldsrc" and path.suffix.lower() not in GOLDSRC_CHECKED:
        return "ok", ""  # thousands of models and sounds; some files are meant to be empty
    try:
        size = path.stat().st_size
        if not size:
            return "bad", "Empty"
        with open(path, "rb") as f:
            text = _CHECKS[port.spec["style"]](port, name, f, size)
    except Broken:
        return "bad", "Damaged or incomplete. Copy it again."
    except OSError:
        return "bad", "Can't be read"
    return text or ("ok", "")


def _check_doom(port, name, f, size):
    ext = Path(name).suffix.lower()
    if ext == ".wad":
        wad = wad_lumps(f, size)
        if not wad:
            return "bad", "Not a Doom WAD"
        if name.lower() == "wads/doom.wad":
            for lump, text in (("E4M1", "Four episodes"), ("E2M1", "The older version with three episodes"), ("E1M1", "Shareware: one episode")):
                if lump in wad[1]:
                    return ("ok" if lump == "E4M1" else "note"), text
    elif ext in DOOM_ARCHIVES:
        archive_names(f, size)


def _check_quake(port, name, f, size):
    if name.lower().endswith(".pak"):
        pak = pak_names(f, size)
        if pak is None:
            return "bad", "Not a Quake file"
        if for_rerelease(f, pak):
            return "bad", "From the 2021 re-release; QuakeQuest needs the original"
        for k in port.spec["paks"]:
            if name.lower() == k["file"]:
                fits = all(n in pak for n in k["has"]) and not any(n in pak for n in k["not"])
                return ("ok", k["title"]) if fits else ("bad", f"This isn't {k['title']}")


def _check_quake2(port, name, f, size):
    low = name.lower()
    if low.endswith(".ogg") and f.read(4) != b"OggS":
        return "bad", "Not a music file"
    if not low.endswith(".pak"):
        return None
    pak = pak_names(f, size)
    if pak is None:
        return "bad", "Not a Quake II file"
    known = next((k for k in port.spec["paks"] if k["file"] == low), None)
    if not known or quake2_pak(known, pak, size):
        return ("ok", known["title"]) if low == "pak0.pak" else None
    if "maps/demo1.bsp" in pak:
        return "note", "The demo. Import pak0.pak of your own Quake II for the whole game."
    no = next((r for r in port.spec["refused"] if r["has"] in pak), None)
    if low == "pak0.pak":
        return "bad", f"This is from {no['title']}" if no else "This isn't Quake II's own file"
    return "note", "Not Quake II's own file of that name"


def _check_quake3(port, name, f, size):
    if not name.lower().endswith(".pk3"):
        return None
    names = quake3_names(f)
    known = next((k for k in port.spec["paks"] if k["file"] == name.lower()), None)
    if known and size == known["size"]:
        return "ok", "The full game" if name.lower().endswith("pak0.pk3") else ""
    if known and size == port.spec["demo_size"]:
        return "note", "The demo. Import pak0.pk3 to pak8.pk3 of your own Quake III Arena for the whole game."
    if known:
        return "note", "Not the original file, so the game may refuse it"
    maps = [n[5:-4] for n in names or zip_names(f) if n.lower().startswith("maps/") and n.lower().endswith(".bsp")]
    return "ok", f"{len(maps)} maps" if len(maps) > 1 else f"Map: {maps[0]}" if maps else ""


def _check_rtcw(port, name, f, size):
    names = {n.lower() for n in zip_names(f)}
    if name.lower() == "main/pak0.pk3":
        if "maps/escape2.bsp" in names:
            return "ok", "The full game"
        if "maps/escape1.bsp" in names:
            return "note", "The demo. Import the Main folder of your own game for the whole game."
        return "bad", "This isn't the file of Return to Castle Wolfenstein"
    maps = single_player_maps(names)
    if maps and name.rpartition("/")[2].lower() not in port.spec["sizes"]:
        return "ok", f"{len(maps)} maps" if len(maps) > 1 else f"Map: {maps[0]}"


def _check_prey(port, name, f, size):
    names = {n.lower() for n in zip_names(f)}
    low = name.lower()
    if low == port.DEMO:
        return "note", "The demo. Import the base folder of your own Prey for the whole game."
    if low == "preybase/pak000.pk4":
        return ("ok", "The full game") if "maps/game/roadhouse.map" in names else ("bad", "This isn't the file of Prey")


def _check_jedi(port, name, f, size):
    if not name.lower().endswith(".pk3"):
        return None
    names, _ = jedi_names(f)
    top, folder, *_ = name.split("/")
    own = {g["top"]: g["title"] for g in port.spec["games"]}
    low = name.lower()
    if low.endswith(("/base/assets0.pk3", "/base/assets1.pk3")):
        game = jedi_game(names)
        if game != top:
            return "bad", f"This is the file of {own[game]}" if game else f"Not a file of {own[top]}"
        return None
    maps = single_player_maps(names)
    if folder.lower() != "base" and maps:
        return "ok", f"{len(maps)} maps" if len(maps) > 1 else f"Map: {maps[0]}"


def _check_raze(port, name, f, size):
    if Path(name).suffix.lower() == ".grp":
        grp_whole(f, size)
    main = {o.lower() for g in port.spec["games"] for a in g["args"] if ":" in a for o in a.partition(":")[2].split("|")}
    main.add("raze/blood/blood.rff")
    if name.lower() in main:
        text = next((t for n, t in port.spec["editions"] if n == size), None)
        return ("ok", text) if text else ("bad", "RazeXR doesn't know this version, so it probably won't start")


def _check_goldsrc(port, name, f, size):
    goldsrc_whole(Path(name).suffix.lower(), f, size)


def _check_doom3(port, name, f, size):
    if not name.lower().endswith(".pk4"):
        return None
    names = {n.lower() for n in zip_names(f)}
    game = next((g for g in port.spec["games"] if name.lower() == f"{g['folder']}/pak000.pk4"), None)
    if game and doom3_game(port, names) is not game:
        return "bad", f"This isn't the file of {game['title']}"


_CHECKS = {"goldsrc": _check_goldsrc, "doom": _check_doom, "quake": _check_quake, "quake2": _check_quake2, "quake3": _check_quake3, "jedi": _check_jedi, "raze": _check_raze,
           "doom3": _check_doom3, "rtcw": _check_rtcw, "prey": _check_prey}


def check_game(port, game):
    """(state, text) for all files a game needs."""
    names = list(dict.fromkeys(port.resolve(f) for f in port.needs(game)))
    if None in names:
        return "bad", ""
    total, notes, whole = 0, [], port.whole(game) or names
    for n in whole:
        try:
            total += (port.data / n).stat().st_size
        except OSError:
            pass
    for n in names:
        state, text = check_file(port, n)
        if state != "ok":
            return state, f"{Path(n).name}: {text}"
        if text:
            notes.append(text)
    base = game.get("base")  # an add-on only works with one exact version of its base game
    if base and crc(port.data / port.resolve(base["file"])) != base["crc"]:
        return "bad", base["text"]
    count = f"{len(whole)} files" if len(whole) > 1 else Path(whole[0]).name
    return "ok", f"Complete: {count}, {readable(total)}" + (f" ({', '.join(dict.fromkeys(notes))})" if notes else "")


def readable(size):
    for unit, step in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if size >= step:
            return f"{size / step:.1f} {unit}" if size < 10 * step else f"{size / step:.0f} {unit}"
    return f"{size} bytes"


# ---- what is on the Frame, and removing it ----

def installed(port):
    """[{id, title, files, size, state, text, games}] for everything a player could remove."""
    out = []
    for title, files in port.sets():
        files = [f for f in files if (port.data / f).is_file()]
        if not files:
            continue
        low = {f.lower() for f in files}
        games = [g["title"] for g in port.games if not g["missing"]
                 and any((port.resolve(n) or "").lower() in low for n in port.needs(g))]
        if not games:
            games = [g["title"] for g in port.games if g["id"] == "folder:" + files[0].split("/")[0]]
        checks = [check_file(port, f) for f in files]
        worst = next((c for want in ("bad", "note") for c in checks if c[0] == want),
                     next((c for c in checks if c[1]), ("ok", "")))
        out.append({"id": files[0], "title": title, "files": files, "state": worst[0], "text": worst[1], "games": games,
                    "size": sum((port.data / f).stat().st_size for f in files)})
    return out


def remove(port, entry):
    """Delete the files of one entry for good; folders only when that leaves them empty."""
    known = {e["id"]: e for e in installed(port)}.get(entry)
    if not known:
        raise PortError("Those files are no longer on the Frame.")
    keep = {port.data / f for f in port.spec.get("folders", [])} | {port.data}
    try:
        for f in known["files"]:
            port.removing(f)
            (port.data / f).unlink()
            folder = (port.data / f).parent
            while folder not in keep and port.data in folder.parents:
                try:
                    folder.rmdir()
                except OSError:
                    break
                folder = folder.parent
    finally:
        port.rescan()
    return known
