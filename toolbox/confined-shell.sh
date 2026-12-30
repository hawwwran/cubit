#!/bin/sh
# confined-shell.sh COMMAND: what Claude Code hands every command to (CLAUDE_CODE_SHELL_PREFIX) when
# run-claude.sh found that its own sandbox does not work here.
exec "${CUBIT_PYTHON:?}" -I "$(dirname "$0")/confine.py" "${CUBIT_FOLDER:?}" bash -c "$1"
