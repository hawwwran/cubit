#!/usr/bin/env bash
# Installs Cubit for this user from the checkout, without Flatpak. uninstall.sh undoes it.
# Needs GTK 4, libadwaita 1.5 or newer and PyGObject from the distribution.
set -eu

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ID=com.hawwwran.cubit
SHARE="$HOME/.local/share"
APP="$SHARE/cubit-app"   # not share/cubit: that is where the projects are

/usr/bin/python3 -c 'import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw
assert Adw.MINOR_VERSION >= 5 or Adw.MAJOR_VERSION > 1, "libadwaita 1.5 or newer is needed"'

rm -rf "$APP"
mkdir -p "$APP/data" "$HOME/.local/bin" "$SHARE/applications" "$SHARE/icons/hicolor/scalable/apps" "$SHARE/icons/hicolor/symbolic/apps"
cp -r "$SRC/cubit" "$SRC/toolbox" "$APP/"
cp -r "$SRC/data/icons" "$APP/data/"
find "$APP" -type d -name __pycache__ -prune -exec rm -rf {} +
install -m 0644 "$SRC/data/$ID.desktop" "$SHARE/applications/$ID.desktop"
install -m 0644 "$SRC/data/icons/hicolor/scalable/apps/$ID.svg" "$SHARE/icons/hicolor/scalable/apps/$ID.svg"
install -m 0644 "$SRC/data/icons/hicolor/symbolic/apps/$ID-symbolic.svg" "$SHARE/icons/hicolor/symbolic/apps/$ID-symbolic.svg"
cat > "$HOME/.local/bin/cubit" <<EOF
#!/usr/bin/env bash
# Made by Cubit's install.sh
exec env PYTHONPATH="$APP" /usr/bin/python3 -P -m cubit "\$@"
EOF
chmod 0755 "$HOME/.local/bin/cubit"
update-desktop-database "$SHARE/applications" >/dev/null 2>&1 || true
gtk-update-icon-cache -f -t "$SHARE/icons/hicolor" >/dev/null 2>&1 || true
echo "Installed. Start Cubit from the app grid or with: cubit"
