#!/bin/sh
# run-agent.sh CLAUDE ARGS...: runs Claude Code with its own folder on PATH. An install
# through npm or nvm needs the node that sits beside it, which a desktop session may not
# have on PATH.
claude=$1
shift
PATH="$(dirname "$claude"):$HOME/.local/bin:$PATH"
export PATH
exec "$claude" "$@"
