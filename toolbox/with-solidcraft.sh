#!/bin/sh
# with-solidcraft.sh COMMAND ARGS...: runs a command that uses the SolidCraft installed on this
# computer, whatever its version. Without one, the solidcraft package has its own from setup.sh.
#
# An AppImage mounts itself when it starts, which an agent's sandbox does not allow. So it is
# mounted here, outside, for as long as the command runs.
PATH="$PATH:$HOME/.local/bin:/usr/local/bin"
export PATH
cli=$(command -v solidcraft-cli)
if [ -z "$SOLIDCRAFT_CLI" ] && [ -n "$cli" ] && "$cli" --version >/dev/null 2>&1; then
    place=$(TMPDIR=/tmp mktemp)
    # not in $TMPDIR, which may be the project's folder
    TMPDIR=/tmp "$cli" --appimage-mount >"$place" 2>/dev/null </dev/null &
    mount=$!
    # $$ goes on as the command below; the mount ends with it
    (tail --pid=$$ -f /dev/null; kill "$mount") >/dev/null 2>&1 </dev/null &
    tries=0
    while [ ! -s "$place" ] && kill -0 "$mount" 2>/dev/null && [ $tries -lt 30 ]; do
        sleep .1
        tries=$((tries + 1))
    done
    folder=$(head -n 1 "$place")
    rm -f "$place"
    [ -n "$folder" ] && [ -x "$folder/usr/bin/solidcraft-cli" ] && cli=$folder/usr/bin/solidcraft-cli
    SOLIDCRAFT_CLI=$cli
    export SOLIDCRAFT_CLI
fi
exec "$@"
