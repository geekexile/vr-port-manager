#!/bin/sh
# Builds the package and installs it on the Frame over SSH, from a Mac or a Linux computer.
#   sh tools/deploy.sh                       uses steamos@frame and your normal SSH setup
#   sh tools/deploy.sh -k ~/.ssh/my_key      uses a specific key
#   sh tools/deploy.sh -f steamos@<address>  if your computer doesn't know the name "frame"
# Plain sh on purpose: the bash on a Mac is from 2007.
set -eu
usage() { echo "Usage: sh tools/deploy.sh [-f user@address] [-k ssh-key]"; }
stop() { echo "$1" >&2; exit 1; }

frame=steamos@frame key=
while getopts f:k:h option; do
    case $option in
        f) frame=$OPTARG ;;
        k) key=$OPTARG ;;
        h) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done
shift $((OPTIND - 1))
[ $# -eq 0 ] || { usage >&2; exit 2; }
[ -z "$key" ] || [ -f "$key" ] || stop "There is no SSH key at $key."

root=$(cd "$(dirname "$0")/.." && pwd)
for tool in python3 ssh; do
    command -v "$tool" >/dev/null 2>&1 || stop "This needs $tool, which isn't on this computer."
done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || stop "This needs Python 3.9 or newer. On a Mac, 'xcode-select --install' brings one."
python3 -m pip --version >/dev/null 2>&1 || stop "This needs pip for Python. On Debian and Ubuntu: sudo apt install python3-pip. On Fedora: sudo dnf install python3-pip. On Arch: sudo pacman -S python-pip."

python3 "$root/tools/build.py" || stop "The build failed."

set -- "$frame"
[ -z "$key" ] || set -- -i "$key" -o IdentitiesOnly=yes "$@"
echo "Installing on $frame"
# Copies and installs in one connection, so a password is asked for only once.
# shellcheck disable=SC2016  # the variables belong to the Frame
ssh "$@" 'set -e; mkdir -p ~/.cache; t=$(mktemp -d -p ~/.cache); trap "rm -rf $t" EXIT; tar xzf - -C "$t"; bash "$t/vr-port-manager/install-on-frame.sh" </dev/null' \
    <"$root/dist/vr-port-manager.tar.gz" || stop "The install failed. Is the Frame awake, and does 'ssh $frame' work?"
