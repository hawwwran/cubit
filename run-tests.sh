#!/usr/bin/env bash
# The tests that need no display, then the ones that run the app (skipped without GTK).
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")"
exec python3 -m unittest discover -s tests -v
