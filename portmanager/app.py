"""The window: connects the port, the saved choices and Steam to the QML interface."""
import argparse
import os
import shutil
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QTimer, QUrl, Property, Signal, Slot
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine

from . import __version__, fetch, files, steam
from .port import Port, PortError, State

ROOT = Path(__file__).resolve().parent.parent
SHARPNESS = (0.5, 1.5)
MSAA = [1, 2, 4]


class Backend(QObject):
    libraryChanged = Signal()
    gamesChanged = Signal()
    detailChanged = Signal()
    statusChanged = Signal()
    messageChanged = Signal()
    busyChanged = Signal()
    filesChanged = Signal()
    confirmChanged = Signal()
    offersChanged = Signal()
    offerStatesChanged = Signal()
    loadingChanged = Signal()
    _finished = Signal(object)  # carries work from the worker thread back to this one

    def __init__(self, ports, state, drop, dry_run=False):
        super().__init__()
        self.all_ports, self.state, self.drop, self.dry_run = ports, state, drop, dry_run
        self._selected = None
        self._message = ""
        self._busy = ""
        self._working = False
        self._confirm = ("", "", None)
        self._items, self._unknown, self._seen = [], [], None
        self._waiting = False
        self._checking = "Looking through the drop folder."
        self._installed = None
        self._games = []
        self._offers = []
        self._queue = []  # [(port, entry)]; the first one is being downloaded
        self._stop = threading.Event()
        self._share = 0
        self._finished.connect(self._back_here, Qt.ConnectionType.QueuedConnection)
        available = self._available()
        self._enter(next((p for p in available if p.id == state.port), available[0]))

    # ---- ports ----

    def _available(self):
        """The ports on this Frame; without any, all of them, so the first can say how to get it."""
        return [p for p in self.all_ports if p.installed] or self.all_ports[:1]

    def _enter(self, port):
        self.port = port
        self._selected = None
        self._installed = None
        self._section = "recent" if self._in_section("recent") else "all"
        self._refresh()
        self.detailChanged.emit()
        self.statusChanged.emit()
        self.filesChanged.emit()
        self.listOffers()

    @Property("QVariantList", notify=statusChanged)
    def ports(self):
        return [{"id": p.id, "title": p.title, "ready": True, "art": self._url(p.cover())} for p in self._available()]

    @Slot(str)
    def choosePort(self, port_id):
        port = next(p for p in self._available() if p.id == port_id)
        self.state.port = port_id
        try:
            self.state.save()
        except OSError as exc:
            self._say(f"Your choice couldn't be saved: {exc}")
        self._enter(port)

    @staticmethod
    def _url(path):
        return QUrl.fromLocalFile(str(path)).toString() if path else ""

    # ---- library ----

    def _card(self, g):
        return {"id": g["id"], "title": g["title"], "ready": not g["missing"],
                "art": self._url(self.port.art(g))}

    def _in_section(self, section):
        ready = [g for g in self.port.games if not g["missing"]]
        if section == "all":
            return ready
        if section == "missing":
            return [g for g in self.port.games if g["missing"]]
        if section == "favourites":
            return [g for g in ready if self.state.favourite(self.port, g)]
        if section == "recent":
            ranked = [(self.state.recent_rank(self.port, g), g) for g in ready]
            return [g for r, g in sorted((x for x in ranked if x[0] is not None), key=lambda x: x[0])]
        return [g for g in ready if g["group"] == section]

    @Property("QVariantList", notify=libraryChanged)
    def sections(self):
        named = [("recent", "Recent"), ("favourites", "Favorites"), ("all", "All")]
        named += [(g["id"], g["title"]) for g in self.port.spec["groups"]] + [("missing", "Missing files")]
        out = [{"id": i, "title": t, "count": len(self._in_section(i))} for i, t in named]
        groups = {g["id"] for g in self.port.spec["groups"]}
        everything = len(self._in_section("all"))  # a group holding every game would only repeat "All"
        return [s for s in out if s["id"] == "all" or s["count"] and not (s["id"] in groups and s["count"] == everything)]

    @Property(str, notify=libraryChanged)
    def section(self):
        return self._section

    @Property("QVariantList", notify=gamesChanged)
    def games(self):
        return self._games

    def _refresh(self):
        """Tell the interface about a changed library; the grid only when its own list differs, as it loses its place."""
        games = [self._card(g) for g in self._in_section(self._section)]
        if games != self._games:
            self._games = games
            self.gamesChanged.emit()
        self.libraryChanged.emit()

    @Slot(str)
    def show(self, section):
        self._section = section
        self.close()
        self._refresh()

    @Property("QVariantMap", notify=libraryChanged)
    def lastPlayed(self):
        recent = self._in_section("recent")
        return self._card(recent[0]) if recent else {}

    # ---- one game ----

    def _game(self):
        return self.port.game(self._selected)

    @Property("QVariantMap", notify=detailChanged)
    def detail(self):
        if self._selected is None:
            return {}
        g = self._game()
        s = self.state.settings(self.port, g)
        on = {m.lower() for m in self.port.usable(g, s["mods"])}
        mods = [{"file": m["file"], "title": m["title"], "kind": m["kind"], "present": m["present"],
                 "on": m["present"] and m["file"].lower() in on} for m in self.port.mods_for(g)]
        kinds = list(dict.fromkeys(m["kind"] for m in mods))
        links = [{"file": "", "game": a["id"], "title": a["title"], "present": True, "on": False} for a in self.port.add_ons(g)]
        state, text = ("", "") if g["missing"] else files.check_game(self.port, g)
        return {**self._card(g), "favourite": self.state.favourite(self.port, g), "note": self.port.note(g), "missing": g["missing"],
                "filesOk": state == "ok", "filesText": text,
                "modGroups": [{"title": k, "mods": [m for m in mods if m["kind"] == k]} for k in kinds] + (
                    [{"title": "Map packs and conversions", "mods": links}] if links else []),
                "supersampling": s["supersampling"], "msaa": s["msaa"], "hasMsaa": "msaa" in self.port.settings,
                "hasSharpness": "supersampling" in self.port.settings, "hint": self.port.spec.get("hint", ""),
                "customised": self.state.customised(self.port, g)}

    @Slot(str)
    def open(self, game_id):
        self._selected = game_id
        self.detailChanged.emit()

    @Slot()
    def close(self):
        self._selected = None
        self.detailChanged.emit()

    @Slot(str)
    def toggleMod(self, file):
        g = self._game()
        self._change(mods=self.port.toggled(g, self.state.settings(self.port, g)["mods"], file))

    @Slot(int)
    def stepSharpness(self, steps):
        value = self.state.settings(self.port, self._game())["supersampling"] + steps * 0.1
        self._change(supersampling=round(min(max(value, SHARPNESS[0]), SHARPNESS[1]), 1))

    @Slot(int)
    def setMsaa(self, value):
        if value in MSAA:
            self._change(msaa=value)

    def _change(self, **values):
        try:
            self.state.change(self.port, self._game(), **values)
        except OSError as exc:
            self._say(f"Your choice couldn't be saved: {exc}")
        self.detailChanged.emit()

    @Slot()
    def resetGame(self):
        self.state.reset(self.port, self._game())
        self.detailChanged.emit()

    @Slot(str)
    def toggleFavourite(self, game_id):
        g = self.port.game(game_id)
        self.state.change(self.port, g, favourite=not self.state.favourite(self.port, g))
        self._refresh()
        self.detailChanged.emit()

    # ---- play ----

    @Slot(str)
    def play(self, game_id):
        if self._busy:
            return
        if self._queue and not self.dry_run:
            self._ask("Downloads stop when a game starts. What isn't finished has to be downloaded again.", "Play",
                      lambda: (self.stopDownloads(), self._play(game_id)))
            return
        self._play(game_id)

    def _play(self, game_id):
        try:
            g = self.port.game(game_id)
            command = self.port.command(g, self.state.settings(self.port, g))
            if self.dry_run:
                self._say(command or f"{self.port.title} starts without a command line.")
                return
            appid = steam.find_appid(self.port)
            self._not_running(self.all_ports)
            self.port.activate(command)
            self.state.played(self.port, g)
        except (PortError, OSError) as exc:
            self._say(str(exc))
            return
        self._refresh()
        self.statusChanged.emit()
        problem = steam.launch(appid, os.getpid()) if appid else f"{self.port.title} isn't in your Steam library."
        if problem:
            self._say(f"{g['title']} is ready, but it couldn't be started from here. "
                      f"Start {self.port.title} from your Steam library.\n\n{problem}")
            return
        self._set_busy(f"Starting {g['title']}")
        QTimer.singleShot(1500, QGuiApplication.quit)

    @staticmethod
    def _not_running(ports):
        busy = steam.running()
        for p in ports:
            if busy and steam.find_appid(p) in busy:
                raise PortError(f"{p.title} is still running. Exit it from the Steam menu, then try again.")

    @Property(str, notify=busyChanged)
    def busy(self):
        return self._busy

    def _set_busy(self, text):
        self._busy = text
        self.busyChanged.emit()

    # ---- data files ----

    @Slot(object)
    def _back_here(self, then):
        """A real slot of this object, so that Qt runs it in the window's thread and not in the worker's."""
        assert QThread.currentThread() is self.thread()
        then()

    def _work(self, job, then):
        """Run job() beside the interface, then then(result, error) in it. One at a time."""
        self._working = True

        def finish(result, error):
            self._working = False
            then(result, error)

        def run():
            result = error = None
            try:
                result = job()
            except (PortError, OSError) as exc:
                error = str(exc)
            except Exception as exc:  # a file nobody foresaw must not leave the window waiting forever
                error = f"Something unexpected went wrong: {exc!r}"
            self._finished.emit(lambda: finish(result, error))
        threading.Thread(target=run, daemon=False).start()

    @Slot()
    def watch(self):
        """Called every few seconds: look into the drop folder again when something in it changed."""
        if self._working or self._busy:
            return
        seen = self.drop.fingerprint()
        waiting = self.drop.arriving(seen)
        if waiting != self._waiting:
            self._waiting = waiting
            self.filesChanged.emit()
        if waiting or seen == self._seen:
            return
        self._seen = seen
        self._check(0, 0)

        def progress(done, total):
            self._finished.emit(lambda: self._check(done, total))

        def show(result, error):
            self._checking = ""
            self._items, self._unknown = result or ([], [])
            if error:
                self._say(f"The drop folder couldn't be read: {error}")
            self.filesChanged.emit()
        self._work(lambda: self.drop.scan(self.all_ports, progress), show)

    def _check(self, done, total):
        self._checking = "Looking through the drop folder." + (
            f" Zip {done + 1} of {total}; big ones take a moment." if total else "")
        self.filesChanged.emit()

    @Property("QVariantMap", notify=filesChanged)
    def dropped(self):
        texts = {"new": "", "have": "Already on this Frame", "replaces": "Replaces the version on this Frame; the old one is kept"}
        items = [{"id": i.id, "title": i.title, "can": i.state != "problem", "problem": i.state == "problem",
                  "button": "Put away" if i.state == "have" else "Import",
                  "text": " · ".join(t for t in (i.port.title, files.readable(i.size), i.problem or texts[i.state]) if t)}
                 for i in self._items]
        names = ", ".join(self._unknown[:6]) + (f" and {len(self._unknown) - 6} more" if len(self._unknown) > 6 else "")
        return {"folder": str(self.drop.path).replace(str(Path.home()), "~", 1), "items": items, "waiting": self._waiting, "checking": self._checking,
                "count": sum(i["can"] for i in items), "unknown": names}

    @Property("QVariantList", notify=filesChanged)
    def installedFiles(self):
        out = []
        for e in self._on_frame():
            name = e["files"][0] if len(e["files"]) == 1 else f"{len(e['files'])} files"
            used = [g for g in e["games"] if g != e["title"] and not e["title"].endswith(": " + g)]
            used = "Used by " + ", ".join(used[:3]) + (f" and {len(used) - 3} more" if len(used) > 3 else "") if used else ""
            text = "" if e["text"] == e["title"] else e["text"]
            out.append({"id": e["id"], "title": e["title"], "problem": e["state"] == "bad",
                        "text": " · ".join(t for t in (name, files.readable(e["size"]), text, used) if t)})
        return out

    @Property(str, notify=filesChanged)
    def installedSize(self):
        return files.readable(sum(e["size"] for e in self._on_frame()))

    def _on_frame(self):
        """What is installed for this port, looked up once until something changes."""
        if self._installed is None:
            try:
                self._installed = files.installed(self.port)
            except OSError:
                self._installed = []
        return self._installed

    def _import(self, items):
        try:
            self._not_running({i.port.id: i.port for i in items}.values())
        except PortError as exc:
            self._say(str(exc))
            return
        self._set_busy(f"Importing {items[0].title}" if len(items) == 1 else f"Importing {len(items)} items")

        def job():
            failed = []
            for i in items:
                try:
                    self.drop.bring(i, self.all_ports)
                except (PortError, OSError) as exc:
                    failed.append(f"{i.title}: {exc}")
            return failed

        def show(failed, error):
            self._set_busy("")
            self._files_changed()
            if error or failed:
                self._say(error or "Not everything was imported. What's left is still in the drop folder.\n\n" + "\n".join(failed[:5]))
        self._work(job, show)

    @Slot(str)
    def importItem(self, item_id):
        self._import_if_idle([i for i in self._items if i.id == item_id and i.state != "problem"])

    @Slot()
    def importAll(self):
        self._import_if_idle([i for i in self._items if i.state != "problem"])

    def _import_if_idle(self, items):
        if items and not self._working and not self._busy:
            self._import(items)

    def _files_changed(self):
        self._seen = None
        self._installed = None
        if self.port not in self._available():
            self._enter(self._available()[0])
        self._refresh()
        self.detailChanged.emit()
        self.statusChanged.emit()
        self.filesChanged.emit()
        self.offerStatesChanged.emit()
        self.watch()

    @Slot(str)
    def askRemove(self, entry_id):
        e = next((e for e in self._installed or [] if e["id"] == entry_id), None)
        if not e or self._working:
            return
        what = f"{len(e['files'])} files" if len(e["files"]) > 1 else e["files"][0]
        lost = "\n\nYou can't play these without it: " + ", ".join(e["games"]) + "." if e["games"] else ""
        self._ask(f"Remove {e['title']} from this Frame?\n\nThis deletes {what} and frees {files.readable(e['size'])}. "
                  f"It can't be undone.{lost}", "Remove", lambda: self._remove(entry_id))

    def _ask(self, text, button, action):
        self._confirm = (text, button, action)
        self.confirmChanged.emit()

    def _remove(self, entry_id):
        try:
            self._not_running([self.port])
            files.remove(self.port, entry_id)
        except (PortError, OSError) as exc:
            self._say(str(exc))
        self._files_changed()

    @Property("QVariantMap", notify=confirmChanged)
    def confirm(self):
        return {"text": self._confirm[0], "button": self._confirm[1]}

    @Slot(bool)
    def answer(self, yes):
        action, self._confirm = self._confirm[2], ("", "", None)
        self.confirmChanged.emit()
        if yes and action:
            action()

    # ---- getting add-ons ----

    @Slot()
    def listOffers(self):
        """Set up the list: what isn't here yet comes first. It keeps its order until the page is opened again."""
        spec, out = self.port.spec, []

        def row(e, text):
            return {"id": e.get("id") or e["page"], "title": e["title"], "about": text}
        here = [e for e in spec.get("get", []) if fetch.have(self.port, e)]
        for g in spec.get("get_groups", []):
            new = [e for e in spec["get"] if e["group"] == g["id"] and e not in here]
            out.append({"title": g["title"], "text": "", "rows": [row(e, self._about(e)) for e in new]})
        hand = {have: [row(e, "\n".join(x for x in (e["page"], e.get("note")) if x)) for e in spec.get("by_hand", [])
                       if fetch.have(self.port, e) == have] for have in (True, False)}
        folder = self.dropped["folder"]
        out.append({"title": "By hand", "text": "These sites don't allow apps to download from them. Open page shows the page in your "
                    f"browser. Put what you download in {folder} on this Frame, then open Files here.", "rows": hand[False]})
        out.append({"title": "Already on this Frame", "text": "", "rows": [row(e, self._about(e)) for e in here] + hand[True]})
        self._offers = [g for g in out if g["rows"]]
        self.offersChanged.emit()
        self.offerStatesChanged.emit()

    @staticmethod
    def _about(e):
        return " · ".join(t for t in (files.readable(e["size"]), "from " + e["from"], f"by {e['by']}" if "by" in e else "", e.get("note", "")) if t)

    @Property("QVariantList", notify=offersChanged)
    def offers(self):
        return self._offers

    @Property(bool, notify=offersChanged)
    def hasOffers(self):
        return bool(self.port.spec.get("get") or self.port.spec.get("by_hand"))

    @Property(str, notify=offersChanged)
    def offersAbout(self):
        if not self.port.spec.get("get"):
            return f"Places with free add-ons for {self.port.title}."
        return (f"Free add-ons for {self.port.title}, fetched from where their makers or an archive offer them. "
                "Each download is checked before it is installed.")

    @Property("QVariantMap", notify=offerStatesChanged)
    def offerStates(self):
        """{entry: {text, button}}, apart from the list itself, so that the rows stay where they are."""
        out = {}
        queued = [e["id"] for p, e in self._queue if p is self.port]
        for e in self.port.spec.get("get", []):
            if e["id"] in queued:
                out[e["id"]] = {"text": "Waiting for its turn", "button": "Cancel"}
            elif fetch.have(self.port, e):
                out[e["id"]] = {"text": "On this Frame", "button": ""}
            else:
                lacks = self.port.lacks(e)
                out[e["id"]] = {"text": "Also needs " + " and ".join(lacks) if lacks else "", "button": "Download"}
        for e in self.port.spec.get("by_hand", []):
            there = fetch.have(self.port, e)
            out[e["page"]] = {"text": "On this Frame" if there else "", "button": "" if there else "Open page"}
        return out

    @Slot(str)
    def openPage(self, page):
        if page not in [e["page"] for e in self.port.spec.get("by_hand", [])]:
            return
        url = "https://" + page
        if self.dry_run:
            self._say(f"{url} would be opened in the browser.")
            return
        problem = f"The browser couldn't be opened. The address is {url}"
        try:
            browser = steam.browse(url)
        except OSError:
            self._say(problem)
            return
        QTimer.singleShot(4000, lambda: self._say(problem) if browser.poll() else None)  # None: still open; 0: handed over

    @Property("QVariantMap", notify=loadingChanged)
    def loading(self):
        """The download that is going on."""
        if not self._queue:
            return {"id": "", "text": "", "short": "", "share": 0}
        port, e = self._queue[0]
        percent = f"{int(self._share * 100)}%"
        text = "Stopping" if self._stop.is_set() else "Putting it in place" if self._share >= 1 else f"Downloading · {percent}"
        return {"id": e["id"] if port is self.port else "", "text": text, "short": percent, "share": self._share}

    @Slot(str)
    def download(self, entry_id):
        e = fetch.entry(self.port, entry_id)
        if not e or self._busy or any(q is e for _, q in self._queue) or fetch.have(self.port, e):
            return
        if self.dry_run:
            self._say(f"{e['title']} would be downloaded from {e['urls'][0]}")
            return
        try:
            self._not_running([self.port])
        except PortError as exc:
            self._say(str(exc))
            return
        self._queue.append((self.port, e))
        if len(self._queue) == 1:
            self._next_download()
        self.offerStatesChanged.emit()

    @Slot(str)
    def cancelDownload(self, entry_id):
        at = next((n for n, (p, e) in enumerate(self._queue) if p is self.port and e["id"] == entry_id), None)
        if at == 0:
            self._stop.set()  # the thread sees it at the next piece of the file
            self.loadingChanged.emit()
        elif at:
            del self._queue[at]
            self.offerStatesChanged.emit()

    @Slot()
    def stopDownloads(self):
        del self._queue[1:]
        self._stop.set()

    def _next_download(self):
        self._stop, self._share = threading.Event(), 0
        self.loadingChanged.emit()
        if not self._queue:
            return
        (port, e), stop = self._queue[0], self._stop
        shown = 0

        def progress(share):
            nonlocal shown
            if int(share * 100) > shown:
                shown = int(share * 100)
                self._finished.emit(lambda: self._progress(share))

        def run():
            folder, error = None, ""
            try:
                folder = fetch.download(e, self.drop, progress, stop)
            except fetch.Cancelled:
                pass
            except (PortError, OSError) as exc:
                error = str(exc)
            except Exception as exc:
                error = f"Something unexpected went wrong: {exc!r}"
            self._finished.emit(lambda: self._put_away(port, e, folder, stop) if folder else self._downloaded(error))
        threading.Thread(target=run, daemon=True).start()  # quitting doesn't wait for it; fetch.clean tidies up

    def _progress(self, share):
        self._share = share
        self.loadingChanged.emit()

    def _put_away(self, port, e, folder, stop):
        """Import what was downloaded, as soon as nothing else is being imported."""
        if self._working or self._busy:
            QTimer.singleShot(200, lambda: self._put_away(port, e, folder, stop))
            return

        def job():
            if stop.is_set():
                shutil.rmtree(folder, ignore_errors=True)
                return
            self._not_running([port])
            fetch.install(port, e, folder, self.drop)
        self._work(job, lambda _, error: self._downloaded(error))

    def _downloaded(self, error):
        self._queue.pop(0)
        self._files_changed()
        self._next_download()
        self.offerStatesChanged.emit()
        if error:
            self._say(f"{self._message}\n\n{error}" if self._message else error)

    # ---- setup page and messages ----

    @Property("QVariantMap", notify=statusChanged)
    def status(self):
        appid = steam.find_appid(self.port)
        return {"port": self.port.title, "installed": self.port.installed, "folder": str(self.port.data),
                "inSteam": bool(appid), "command": self.port.current_command(), "version": __version__,
                "ready": len(self._in_section("all"))}

    @Slot()
    def rescan(self):
        if self._working:
            return
        self._seen = None
        for p in self.all_ports:
            p.rescan()
        available = self._available()
        self._enter(self.port if self.port in available else available[0])

    @Slot()
    def restore(self):
        if self.dry_run:
            return
        try:
            self.port.restore()
        except (PortError, OSError) as exc:
            self._say(str(exc))
        self.statusChanged.emit()

    @Property(str, notify=messageChanged)
    def message(self):
        return self._message

    def _say(self, text):
        self._message = text
        self.messageChanged.emit()

    @Slot()
    def dismiss(self):
        self._say("")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="vr-port-manager")
    ap.add_argument("--port", help="show only this one (the name of a file in ports)")
    ap.add_argument("--data", help="with --port: its data folder, for trying the app away from the Frame")
    ap.add_argument("--drop", type=Path, default=Path.home() / "VRPortDrop", help="the folder to import from")
    ap.add_argument("--state", help="where to keep choices")
    ap.add_argument("--dry-run", action="store_true", help="show the command line instead of writing and starting")
    ap.add_argument("--windowed", action="store_true")
    args = ap.parse_args(argv)
    if args.data and not args.port:
        ap.error("--data needs --port")

    app = QGuiApplication(sys.argv[:1])
    app.setApplicationName("VR Port Manager")
    app.setDesktopFileName("vr-port-manager")
    app.setWindowIcon(QIcon(str(ROOT / "assets/vr-port-manager-icon-256.png")))
    font = QFont("Noto Sans" if sys.platform != "win32" else "Segoe UI")
    app.setFont(font)
    state = args.state or Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "vr-port-manager/state.json"
    ports = [Port.load(p, data=args.data) for p in sorted((ROOT / "ports").glob(f"{args.port or '*'}.json"))]
    if not ports:
        ap.error(f"there is no ports/{args.port}.json")
    if not args.dry_run:
        try:  # Steam adds the library entry a moment after the install, so the installer may have been too early
            steam.add_artwork(Path.home(), ROOT)
        except OSError as e:
            print("No library artwork:", e, file=sys.stderr)
    try:
        args.drop.mkdir(exist_ok=True)
    except OSError:
        pass  # an empty list says where the files should go
    drop = files.DropFolder(args.drop)
    fetch.clean(drop)
    backend = Backend(ports, State(state), drop, args.dry_run)
    engine = QQmlApplicationEngine()
    engine.setInitialProperties({"backend": backend, "windowed": args.windowed})
    engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("qml") / "Main.qml")))
    if not engine.rootObjects():
        return 1
    app.aboutToQuit.connect(backend.stopDownloads)
    code = app.exec()
    del engine  # before the backend, so no binding is left looking at a dead object
    return code
