"""Getting free add-ons: download a file the catalogue knows, check it, and hand it to the importer.

What can be downloaded is in ports/<id>.json: "get" (the app fetches it, from where its maker or an archive offers it)
and "by_hand" (sites that don't want programs to download from them). No Qt in here.
"""
import hashlib
import http.client
import shutil
import urllib.error
import urllib.request

from .files import DropFolder
from .port import PortError

FOLDER = ".downloads"  # in the drop folder, which skips hidden names
BLOCK = 1 << 17
MARGIN = 1 << 28
WAIT = 20  # seconds without any data before a server is given up
HEADERS = {"User-Agent": "addon-downloader/1.0"}


class Cancelled(Exception):
    """The player pressed Cancel."""


def entry(port, entry_id):
    return next((e for e in port.spec.get("get", []) if e["id"] == entry_id), None)


def have(port, e):
    """Whether everything from this entry is on the Frame. A name ending in / stands for a whole folder."""
    return all(any(k.lower().startswith(f.lower()) for k in port.files) if f.endswith("/") else port.resolve(f) for f in e["files"])


def _transfer(url, e, target, progress, stop):
    """One attempt. Raises OSError when the server fails, ValueError when what it sends isn't the file we know."""
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=WAIT) as r:
        length = r.headers.get("Content-Length")
        if length and length.isdigit() and int(length) != e["size"]:
            raise ValueError("size")
        digest, done = hashlib.sha256(), 0
        with open(target, "wb") as f:
            while block := r.read(BLOCK):
                if stop.is_set():
                    raise Cancelled
                done += len(block)
                if done > e["size"]:
                    raise ValueError("size")
                f.write(block)
                digest.update(block)
                progress(done / e["size"])
    if done < e["size"]:
        raise OSError("the connection broke off")
    if digest.hexdigest() != e["sha256"]:
        raise ValueError("checksum")


def download(e, drop, progress, stop):
    """Fetch an entry into a folder of its own and return that folder. Nothing stays behind unless it is the right file."""
    folder = drop.path / FOLDER / e["id"]
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    try:
        if shutil.disk_usage(folder).free < e["size"] + MARGIN:
            raise PortError(f"There isn't enough room on the Frame for {e['title']}.")
        changed, problem = False, ""
        for url in e["urls"]:
            if stop.is_set():
                raise Cancelled
            try:
                _transfer(url, e, folder / e.get("save", url.rpartition("/")[2]), progress, stop)
                return folder
            except ValueError:
                changed = True
            except (OSError, http.client.HTTPException) as exc:  # URLError is an OSError
                problem = str(getattr(exc, "reason", None) or exc)
                if isinstance(exc, urllib.error.HTTPError):
                    problem = f"The server answered {exc.code}."
                    exc.close()
        if changed:
            raise PortError(f"{e['title']} wasn't installed. What {e['from']} sent isn't the file that was checked for this app: "
                            "it has changed, or it got damaged on the way.")
        raise PortError(f"{e['title']} couldn't be downloaded from {e['from']}. Check the Frame's internet connection, "
                        f"or try again later.\n\n{problem}")
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def install(port, e, folder, drop):
    """Bring a download to its port the way the drop folder does. Only the files the catalogue names; nothing else in it is used."""
    try:
        here = DropFolder(folder, settle=0, replaced=drop.path)
        found, _ = here.scan([port])
        names = [f.lower() for f in e["files"]]

        def wanted(dest):
            return any(dest.lower().startswith(n) if n.endswith("/") else dest.lower() == n for n in names)
        for item in found:
            if all(wanted(d) for _, d in item.moves):
                here.bring(item, [port])
        port.rescan()
        if not have(port, e):
            raise PortError(f"{e['title']} was downloaded, but the files that should be in it weren't found.")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def clean(drop):
    """Remove what an interrupted download left behind."""
    shutil.rmtree(drop.path / FOLDER, ignore_errors=True)
