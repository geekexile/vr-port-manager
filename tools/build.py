"""Builds dist/vr-port-manager.tar.gz for the Frame (ARM64), on any computer with Python and pip.

Qt comes as ready-made ARM64 wheels from PyPI, so nothing is compiled. The wheels are kept in build/wheels."""
import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from portmanager.steam import ARTWORK  # noqa: E402

QT = "6.12.1"
WHEELS = ROOT / "build/wheels"
OUT = ROOT / "dist/vr-port-manager.tar.gz"
# Developer tools and Qt parts the app never loads (about a third of the size)
SKIP = re.compile(r"^PySide6/((assistant|designer|linguist|lupdate|lrelease|qmlls|qmlformat|qmllint|balsam\w*|svgtoqml|qsb)$"
                  r"|Qt/(metatypes|translations|libexec|include)/|(typesystems|include|glue|doc|scripts)/"
                  r"|Qt/plugins/(sqldrivers|qmltooling|designer|printsupport)/"
                  r"|Qt/plugins/(imageformats/libqpdf|platforminputcontexts/libqtvirtualkeyboard)|Qt/lib/libQt6QmlLocalStorage"
                  r"|Qt/lib/libQt6(Designer|Help|Sql|PrintSupport|QmlCompiler)|.*\.pyi$)")


def add(tar, name, data, mode=0o644):
    info = tarfile.TarInfo("vr-port-manager/" + name)
    info.size, info.mode = len(data), mode
    from io import BytesIO
    tar.addfile(info, BytesIO(data))


def main():
    WHEELS.mkdir(parents=True, exist_ok=True)
    wheels = [next(WHEELS.glob(f"{n}-{QT}-*aarch64.whl"), None) for n in ("pyside6_essentials", "shiboken6")]
    if None in wheels:
        subprocess.run([sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:", "-d", str(WHEELS),
                        "--python-version", "3.14", "--platform", "manylinux_2_39_aarch64",
                        f"PySide6-Essentials=={QT}", f"shiboken6=={QT}"], check=True)
        wheels = [next(WHEELS.glob(f"{n}-{QT}-*aarch64.whl")) for n in ("pyside6_essentials", "shiboken6")]
    OUT.parent.mkdir(exist_ok=True)
    with tarfile.open(OUT, "w:gz", compresslevel=4) as tar:
        for folder, pattern in (("portmanager", "**/*"), ("ports", "*.json")):
            for p in sorted((ROOT / folder).glob(pattern)):
                if p.is_file() and "__pycache__" not in p.parts:
                    add(tar, p.relative_to(ROOT).as_posix(), p.read_bytes())
        for name in ("icon-256", *(f"library-{n}" for n in ARTWORK.values())):
            add(tar, f"assets/vr-port-manager-{name}.png", (ROOT / f"assets/vr-port-manager-{name}.png").read_bytes())
        # Steam keeps the path of the icon it was given at the first install, so this one's name never changes
        add(tar, "icon.png", (ROOT / "assets/vr-port-manager-icon-512.png").read_bytes())
        add(tar, "LICENSE", (ROOT / "LICENSE").read_bytes())
        for script, name in (("launch.sh", "launch.sh"), ("tools/install-on-frame.sh", "install-on-frame.sh")):
            add(tar, name, (ROOT / script).read_bytes().replace(b"\r\n", b"\n"), 0o755)
        for wheel in wheels:
            with zipfile.ZipFile(wheel) as z:
                for i in z.infolist():
                    if not i.is_dir() and not SKIP.match(i.filename):
                        add(tar, "lib/" + i.filename, z.read(i))
    print(f"{OUT} ({OUT.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
