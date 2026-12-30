#!/bin/sh
# run-claude.sh PYTHON OWN CONFINED PROGRAM ARGS...: runs Claude Code in the current folder, a project, with
# the settings OWN, which have it use its own sandbox. Where that cannot start, with CONFINED: then every
# command goes through confine.py, and so needs no permission. Without either sandbox it gets OWN as well,
# and refuses to start.
here=$(cd "$(dirname "$0")" && pwd)
python=$1
own=$2
confined=$3
shift 3
if [ "$(sh "$here/sandbox.sh" "$python" "$PWD/work")" = confined ]; then
    CUBIT_PYTHON=$python
    CUBIT_FOLDER=$PWD
    CLAUDE_CODE_SHELL_PREFIX=$here/confined-shell.sh
    # Both put files in /tmp otherwise, which is closed
    TMPDIR=$PWD/work/.tmp
    CLAUDE_CODE_TMPDIR=$TMPDIR
    mkdir -p "$TMPDIR"
    chmod +x "$CLAUDE_CODE_SHELL_PREFIX"
    export CUBIT_PYTHON CUBIT_FOLDER CLAUDE_CODE_SHELL_PREFIX TMPDIR CLAUDE_CODE_TMPDIR
    exec sh "$here/run-agent.sh" "$@" --settings "$confined" --allowedTools Read,Glob,Grep,Bash
fi
exec sh "$here/run-agent.sh" "$@" --settings "$own" --allowedTools Read,Glob,Grep
