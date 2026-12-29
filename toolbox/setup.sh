#!/bin/sh
# setup.sh check|install DATA_DIR AGENT CLAUDE_PATH CODEX_PATH: is this computer ready for
# Cubit's agent, and the one part of getting ready that needs no password, the Python packages.
# AGENT is claude, codex, or "" for whichever is here, Claude Code first. An empty path finds it.
# Prints "::agent ID", "::ok NAME DETAIL", "::fail NAME DETAIL" and "::step TEXT"; the rest is log.
action=$1
data=$2
agent=$3
claude_path=$4
codex_path=$5
here=$(cd "$(dirname "$0")" && pwd)
venv="$data/venv"
stamp="$venv/.cubit-requirements"

# find_program NAME WANTED
find_program() {
    wanted=$2
    for candidate in "$wanted" "$(command -v "$1" 2>/dev/null)" "$HOME/.local/bin/$1" \
        "$HOME/.claude/local/$1" "$HOME/.npm-global/bin/$1" "$HOME/bin/$1" "/usr/local/bin/$1" \
        "$(bash -lic "command -v $1" 2>/dev/null | tail -n 1)"; do
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then
            echo "$candidate"
            return
        fi
        [ "$candidate" = "$wanted" ] && [ -n "$wanted" ] && return
    done
}

signed_in() {
    if [ "$agent" = codex ]; then
        sh "$here/run-agent.sh" "$program" login status >/dev/null 2>&1
    else
        sh "$here/run-agent.sh" "$program" auth status 2>/dev/null | grep -q '"loggedIn": *true'
    fi
}

# Tries Codex's sandbox out: writing in its folder has to work, writing beside it must not.
codex_sandbox() {
    probe="$data/.sandbox-probe"
    rm -rf "$probe"
    mkdir -p "$probe/inside" || return 1
    (cd "$probe/inside" && sh "$here/run-agent.sh" "$program" sandbox -c 'sandbox_mode="workspace-write"' \
        -c sandbox_workspace_write.exclude_slash_tmp=true -c sandbox_workspace_write.exclude_tmpdir_env_var=true \
        -- sh -c 'echo x > made; echo x > ../escaped; true') >/dev/null 2>&1
    [ -f "$probe/inside/made" ] && [ ! -e "$probe/escaped" ]
    works=$?
    rm -rf "$probe"
    return $works
}

check() {
    if [ "$agent" = codex ]; then
        program=$(find_program codex "$codex_path")
    else
        program=$(find_program claude "$claude_path")
        if [ -z "$agent$program" ]; then
            program=$(find_program codex "$codex_path")
            [ -n "$program" ] && agent=codex
        fi
    fi
    agent=${agent:-claude}
    echo "::agent $agent"
    if [ -n "$program" ]; then
        echo "::ok agent $program"
        if signed_in; then echo "::ok login"; else echo "::fail login"; fi
    else
        echo "::fail agent"
    fi

    if [ "$agent" = codex ]; then
        if [ -n "$program" ] && codex_sandbox; then
            echo "::ok sandbox"
        elif ! command -v bwrap >/dev/null 2>&1; then
            echo "::fail sandbox missing"
        else
            echo "::fail sandbox blocked"
        fi
    elif ! command -v bwrap >/dev/null 2>&1 || ! command -v socat >/dev/null 2>&1; then
        echo "::fail sandbox missing"
    elif bwrap --ro-bind / / --dev /dev --proc /proc --unshare-net true >/dev/null 2>&1; then
        # Claude Code makes a second sandbox inside the first, which some AppArmor profiles forbid
        if bwrap --ro-bind / / --dev /dev --proc /proc --unshare-user --unshare-pid --unshare-net unshare -Ur true >/dev/null 2>&1; then
            echo "::ok sandbox"
        else
            echo "::fail sandbox nested"
        fi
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
    "$venv/bin/python" -m pip install --disable-pip-version-check --no-input --only-binary :all: --no-deps \
        -r "$here/requirements.txt" || { echo "::fail python packages"; exit 1; }
    echo "::step Preparing SolidCraft"
    sh "$here/with-solidcraft.sh" "$venv/bin/python" "$here/warm-up.py" || { echo "::fail python solidcraft"; exit 1; }
    cp "$here/requirements.txt" "$stamp"
    check
}

case "$action" in
    check) check ;;
    install) install ;;
    *) echo "usage: setup.sh check|install DATA_DIR [AGENT [CLAUDE_PATH [CODEX_PATH]]]" >&2; exit 2 ;;
esac
