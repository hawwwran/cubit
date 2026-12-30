#!/bin/sh
# sandbox.sh PYTHON FOLDER: which sandbox keeps Claude Code's commands in the project on this computer.
# "own": Claude Code's. "confined": confine.py, tried out in FOLDER. Otherwise neither works, and it says
# what is wrong with the first: "missing", "nested" or "blocked".
here=$(cd "$(dirname "$0")" && pwd)
python=$1
probe=$2/.sandbox-probe

confined() {
    rm -rf "$probe"
    mkdir -p "$probe/inside" || return 1
    "$python" -I "$here/confine.py" "$probe/inside" sh -c 'echo x > "$1/inside/made"; echo x > "$1/escaped"; true' sh "$probe" >/dev/null 2>&1
    [ -f "$probe/inside/made" ] && [ ! -e "$probe/escaped" ]
    works=$?
    rm -rf "$probe"
    return $works
}

if ! command -v bwrap >/dev/null 2>&1 || ! command -v socat >/dev/null 2>&1; then
    trouble=missing
elif ! bwrap --ro-bind / / --dev /dev --proc /proc --unshare-net true >/dev/null 2>&1; then
    trouble=blocked
# Claude Code makes a second sandbox inside the first, which some AppArmor profiles forbid
elif ! bwrap --ro-bind / / --dev /dev --proc /proc --unshare-user --unshare-pid --unshare-net unshare -Ur true >/dev/null 2>&1; then
    trouble=nested
else
    echo own
    exit
fi
if confined; then echo confined; else echo $trouble; fi
