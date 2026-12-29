#!/bin/sh
# setup.sh check|install DATA_DIR [CLAUDE]: is this computer ready for Cubit's agent, and
# the one part of getting ready that needs no password, the Python packages.
# Prints "::ok NAME DETAIL", "::fail NAME DETAIL" and "::step TEXT"; the rest is log.
action=$1
data=$2
wanted=$3
here=$(cd "$(dirname "$0")" && pwd)
venv="$data/venv"
stamp="$venv/.cubit-requirements"

find_claude() {
    for candidate in "$wanted" "$(command -v claude 2>/dev/null)" "$HOME/.local/bin/claude" \
        "$HOME/.claude/local/claude" "$HOME/.npm-global/bin/claude" "$HOME/bin/claude" /usr/local/bin/claude \
        "$(bash -lic 'command -v claude' 2>/dev/null | tail -n 1)"; do
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then
            echo "$candidate"
            return
        fi
        [ "$candidate" = "$wanted" ] && [ -n "$wanted" ] && return
    done
}

check() {
    claude=$(find_claude)
    if [ -n "$claude" ]; then
        echo "::ok claude $claude"
        if sh "$here/run-agent.sh" "$claude" auth status 2>/dev/null | grep -q '"loggedIn": *true'; then
            echo "::ok login"
        else
            echo "::fail login"
        fi
    else
        echo "::fail claude"
    fi

    if ! command -v bwrap >/dev/null 2>&1 || ! command -v socat >/dev/null 2>&1; then
        echo "::fail sandbox missing"
    elif bwrap --ro-bind / / --dev /dev --proc /proc --unshare-net true >/dev/null 2>&1; then
        echo "::ok sandbox"
    else
        echo "::fail sandbox blocked"
    fi

    if [ -x "$venv/bin/python" ] && cmp -s "$here/requirements.txt" "$stamp"; then
        echo "::ok python"
    else
        echo "::fail python"
    fi
}

install() {
    echo "::step Creating the Python environment"
    mkdir -p "$data" || exit 1
    rm -rf "$venv"
    if ! python3 -m venv "$venv"; then
        rm -rf "$venv"
        if command -v uv >/dev/null 2>&1; then
            uv venv --seed "$venv" || exit 1
        else
            echo "::fail python venv"
            exit 1
        fi
    fi
    echo "::step Downloading the measuring tools"
    "$venv/bin/python" -m pip install --disable-pip-version-check --no-input --only-binary :all: \
        -r "$here/requirements.txt" || { echo "::fail python packages"; exit 1; }
    echo "::step Preparing SolidCraft"
    "$venv/bin/python" "$here/warm-up.py" || { echo "::fail python solidcraft"; exit 1; }
    cp "$here/requirements.txt" "$stamp"
    check
}

case "$action" in
    check) check ;;
    install) install ;;
    *) echo "usage: setup.sh check|install DATA_DIR [CLAUDE]" >&2; exit 2 ;;
esac
