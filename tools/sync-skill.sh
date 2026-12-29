#!/usr/bin/env bash
# Copies the measuring skill from the measure-cube checkout, where it is maintained.
set -eu
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source="${1:-$here/../measure-cube/skill/merici-kostka}"
[ -f "$source/SKILL.md" ] || { echo "no skill in $source" >&2; exit 1; }
rm -rf "$here/toolbox/merici-kostka"
cp -r "$source" "$here/toolbox/merici-kostka"
rm -rf "$here/toolbox/merici-kostka/scripts/__pycache__" "$here/toolbox/merici-kostka/scripts/rozmery.json"
git -C "$here" status --short toolbox
