#!/usr/bin/env bash
# Starts VR Port Manager from Steam or Desktop Mode. Its output goes to launcher.log next to the saved choices.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
data="${XDG_DATA_HOME:-$HOME/.local/share}/vr-port-manager"
mkdir -p "$data"
exec >"$data/launcher.log" 2>&1
# Steam's own libraries and overlay hook don't mix with the system Python.
unset LD_PRELOAD LD_LIBRARY_PATH PYTHONHOME
export PYTHONPATH="$PWD/lib"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}"
export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb;wayland}"
started=$SECONDS
/usr/bin/python3 -s -m portmanager "$@"
code=$?
# A graphics driver problem shows up as a crash right at the start: draw without the GPU instead.
if [[ $code =~ ^(132|134|135|139)$ ]] && (( SECONDS - started < 10 )); then
    echo "crashed with $code, trying again without the GPU"
    QT_QUICK_BACKEND=software /usr/bin/python3 -s -m portmanager "$@"
    code=$?
fi
exit $code
