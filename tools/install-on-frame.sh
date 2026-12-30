#!/usr/bin/env bash
# Runs on the Frame, from the unpacked package: puts the app in place and adds it to Steam once.
set -euo pipefail
src="$(dirname "$(readlink -f "$0")")"
app="$HOME/Applications/vr-port-manager"
[[ -f "$src/launch.sh" && -d "$src/lib/PySide6" ]] || { echo "Run this from the unpacked package." >&2; exit 1; }
mkdir -p "$app" "$HOME/.local/share/applications"
# --checksum: the packaged files all carry the same date, so a change that keeps a file's size would be skipped
rsync -a --checksum --delete --exclude install-on-frame.sh "$src/" "$app/"
chmod +x "$app/launch.sh"
desktop="$HOME/.local/share/applications/vr-port-manager.desktop"
cat >"$desktop" <<D
[Desktop Entry]
Type=Application
Name=VR Port Manager
Comment=Manage the files of Dr Beef's VR ports and play their games
Exec="$app/launch.sh"
Icon=$app/icon.png
Terminal=false
Categories=Game;
D
echo "Installed in $app"
mkdir -p "$HOME/VRPortDrop"
# Up to 0.3 this app was called Frame Launcher: take its saved choices along, and let its library entry open this one.
old="$HOME/Applications/frame-launcher"
if [[ -d "$old/beeflauncher" ]]; then
    was="$HOME/.local/share/frame-launcher/state.json" now="$HOME/.local/share/vr-port-manager/state.json"
    mkdir -p "$(dirname "$now")"
    [[ -f "$was" && ! -e "$now" ]] && cp "$was" "$now"
    rm -rf "$old"
    mkdir "$old"
    printf '#!/bin/sh\nexec "%s/launch.sh" "$@"\n' "$app" >"$old/launch.sh"
    chmod +x "$old/launch.sh"
    rm -f "$HOME/.local/share/applications/frame-launcher.desktop"
fi
if grep -qs "$app/launch.sh" "$HOME"/.local/share/Steam/userdata/*/config/shortcuts.vdf; then
    echo "Already in the Steam library."
elif pgrep -x steam >/dev/null; then
    steamos-add-to-steam "$desktop" >/dev/null 2>&1 && echo "Asked Steam to add it to the library."
else
    echo "Steam isn't running. Start it and run this again to add the library entry."
fi
# A new entry takes Steam a moment; if this is too early, the app adds the pictures when it starts.
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$app" python3 -c 'import sys, pathlib
from portmanager import steam
if steam.add_artwork(pathlib.Path.home(), pathlib.Path(sys.argv[1])):
    print("Added the library artwork. If Steam does not show it yet, restart Steam.")' "$app" || echo "The library artwork could not be added."
