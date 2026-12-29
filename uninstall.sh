#!/usr/bin/env bash
# Removes what install.sh installed. Projects in ~/.local/share/cubit stay.
set -eu
ID=com.hawwwran.cubit
SHARE="$HOME/.local/share"
rm -rf "$SHARE/cubit-app"
rm -f "$HOME/.local/bin/cubit" "$SHARE/applications/$ID.desktop" "$SHARE/icons/hicolor/scalable/apps/$ID.svg" \
    "$SHARE/icons/hicolor/symbolic/apps/$ID-symbolic.svg"
update-desktop-database "$SHARE/applications" >/dev/null 2>&1 || true
echo "Removed. Your projects are still in $SHARE/cubit"
