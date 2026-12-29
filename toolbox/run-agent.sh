#!/bin/sh
# run-agent.sh PROGRAM ARGS...: runs the agent with its own folder on PATH. An install
# through npm or nvm needs the node that sits beside it, which a desktop session may not
# have on PATH.
program=$1
shift
PATH="$(dirname "$program"):$HOME/.local/bin:$PATH"
export PATH
exec "$program" "$@"
