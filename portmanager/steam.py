"""Starting a port through the Frame's Steam. A port must be started by Steam to get its container and VR session."""
import os
import re
import shutil
import struct
import subprocess
import time
from pathlib import Path


def parse_vdf(data):
    """Steam's binary KeyValues (shortcuts.vdf) as nested dicts. Read only: this app never edits Steam's files."""
    pos = 0

    def string():
        nonlocal pos
        end = data.index(b"\0", pos)
        text = data[pos:end].decode("utf-8", "replace")
        pos = end + 1
        return text

    def table():
        nonlocal pos
        out = {}
        while pos < len(data):
            kind = data[pos]
            pos += 1
            if kind == 8:
                break
            key = string()
            if kind == 0:
                out[key] = table()
            elif kind == 1:
                out[key] = string()
            elif kind in (2, 3):
                out[key] = struct.unpack_from("<I" if kind == 2 else "<f", data, pos)[0]
                pos += 4
            elif kind == 7:
                out[key] = struct.unpack_from("<Q", data, pos)[0]
                pos += 8
            else:
                raise ValueError(f"unknown value type {kind}")
        return out

    return table()


def find_appid(port):
    """Steam's id for the port's library entry, or None when it isn't in the library."""
    launchers = {str(port.anchor / "launch.sh")}
    devkit = port.home / "devkit-game"  # FramePort's fallback entries link to the same launcher
    try:
        for d in devkit.iterdir():
            link = d / "launch.sh"
            if link.is_symlink() and os.readlink(link) in launchers:
                launchers.add(str(link))
    except OSError:
        pass
    return next((appid for _, appid in entries_for(port.home, launchers)), None)


def entries_for(home, launchers):
    """(the account's config folder, Steam's id) of each library entry that starts one of launchers, latest account first."""
    users = home / ".local/share/Steam/userdata"
    for vdf in sorted(users.glob("*/config/shortcuts.vdf"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            entries = parse_vdf(vdf.read_bytes()).get("shortcuts", {})
        except (OSError, ValueError, struct.error):
            continue
        for e in entries.values():
            low = {k.lower(): v for k, v in e.items()} if isinstance(e, dict) else {}
            if str(low.get("exe", "")).strip('"') in launchers and low.get("appid"):
                yield vdf.parent, low["appid"]


# Where Steam looks for a library entry's pictures: config/grid/<id><ending>.<type>
ARTWORK = {"p": "capsule", "": "header", "_hero": "hero-1920", "_logo": "logo"}


def add_artwork(home, app):
    """Gives this app's own library entry its pictures. Pictures that are already there stay. Returns how many were added."""
    added = 0
    for config, appid in entries_for(home, {str(app / "launch.sh")}):
        grid = config / "grid"
        for ending, name in ARTWORK.items():
            picture = app / f"assets/vr-port-manager-library-{name}.png"
            # Steam also keeps <id>.json there, for where the logo goes
            there = [p for p in grid.glob(f"{appid}{ending}.*") if p.suffix != ".json"]
            if picture.is_file() and not there:
                grid.mkdir(exist_ok=True)
                shutil.copyfile(picture, grid / f"{appid}{ending}.png")
                added += 1
    return added


def game_url(appid):
    return f"steam://rungameid/{(appid << 32) | 0x02000000}"


# The first podman command after a boot leaves a helper (catatonit) running for good. Started from here it would belong
# to this app's Steam session, and Steam would show the app as running long after it closed. systemd starts it instead.
CONTAINERS = ["systemd-run", "--user", "--quiet", "--collect", "--pipe", "--wait", "podman", "ps", "--format", "{{.Names}}"]


def running():
    """Ids of the ports whose container is up. Podman being absent or slow must never block Play."""
    try:
        p = subprocess.run(CONTAINERS, capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {int(n.rsplit("-", 1)[1]) for n in p.stdout.split() if re.fullmatch(r"lepton-steamlaunch-\d+", n)}


# Steam runs one game at a time and ends everything a game started when it closes. So the request is handed to
# systemd, waits for this app to be gone, and only then asks Steam to start the port.
HANDOFF = ('for i in $(seq 60); do kill -0 "$1" 2>/dev/null || break; sleep 0.25; done; sleep 2; '
           'exec steam -ifrunning "$2"')


def browse(url):
    """Open a page in the browser that is set as the default. Returns the process: a browser may stay in it until it closes.

    It stays a child of this app, because the Frame only shows windows that belong to what Steam started."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "QT_QPA_PLATFORM", "QT_QUICK_BACKEND")}
    return subprocess.Popen(["xdg-open", url], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def launch_command(appid, wait_pid):
    return ["systemd-run", "--user", "--collect", "--quiet", f"--unit=vr-port-manager-{time.time_ns()}",
            "bash", "-c", HANDOFF, "vr-port-manager", str(wait_pid), game_url(appid)]


def launch(appid, wait_pid):
    """Returns an error text, or None once the request is handed over."""
    if not shutil.which("systemd-run") or not shutil.which("steam"):
        return "Steam can't be reached from here."
    try:
        p = subprocess.run(launch_command(appid, wait_pid), capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    return None if p.returncode == 0 else (p.stderr.strip() or "systemd-run failed")
