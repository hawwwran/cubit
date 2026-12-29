#!/bin/sh
# skill.sh check|install claude|codex: does the agent know the measuring skill outside Cubit
# too, and is it this version? Runs on the host, for the profile in CLAUDE_CONFIG_DIR or CODEX_HOME.
# Prints "::skill current|outdated|missing" and "::account PATH" for a different copy that
# came from the user's Claude account, which only the account can change (Codex has none).
name=measuring-cube
here=$(cd "$(dirname "$0")" && pwd)
source="$here/$name"
case "$2" in
    claude) skills="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills" ;;
    codex) skills="${CODEX_HOME:-$HOME/.codex}/skills" ;;
    *) echo "usage: skill.sh check|install claude|codex" >&2; exit 2 ;;
esac
target="$skills/$name"
sizes=scripts/sizes.json

same() {
    diff -r -x __pycache__ -x sizes.json "$source" "$1" >/dev/null 2>&1
}

# The account's copy has the name in SKILL.md quoted, which is no difference.
same_but_quotes() {
    diff -r -x __pycache__ -x sizes.json -x SKILL.md "$source" "$1" >/dev/null 2>&1 &&
        sed 's/^name: "\(.*\)"$/name: \1/' "$1/SKILL.md" | cmp -s - "$source/SKILL.md"
}

check() {
    # Sizes measured in Cubit belong to the skill; without them, the user's own file is left be.
    if [ ! -e "$target/SKILL.md" ]; then
        echo "::skill missing"
    elif same "$target" && { [ ! -f "$source/$sizes" ] || cmp -s "$source/$sizes" "$target/$sizes"; }; then
        echo "::skill current"
    else
        echo "::skill outdated"
    fi
    # merici-kostka is what the skill was called before it was translated.
    for copy in "$skills"/synced/*/"$name" "$skills"/synced/*/merici-kostka; do
        if [ -f "$copy/SKILL.md" ] && ! same_but_quotes "$copy"; then
            echo "::account $copy"
        fi
    done
}

install() {
    fresh="$skills/.$name.new"
    mkdir -p "$skills" && rm -rf "$fresh" && cp -R "$source" "$fresh" || exit 1
    rm -rf "$fresh/scripts/__pycache__"
    if [ ! -f "$fresh/$sizes" ] && [ -f "$target/$sizes" ]; then
        cp "$target/$sizes" "$fresh/$sizes" || exit 1
    fi
    rm -rf "$target" && mv "$fresh" "$target" || exit 1
    check
}

case "$1" in
    check) check ;;
    install) install ;;
    *) echo "usage: skill.sh check|install claude|codex" >&2; exit 2 ;;
esac
