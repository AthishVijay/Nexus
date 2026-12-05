#!/usr/bin/env bash
# NEXUS installer: venv, dependencies, data dirs, database, launcher and icon.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$APP_DIR/.venv"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/nexus"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/nexus"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
DESKTOP="$APPS_DIR/nexus.desktop"

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31mInstall failed:\033[0m %s\n' "$*" >&2; exit 1; }
trap 'fail "step on line $LINENO did not complete"' ERR

command -v python3 >/dev/null || fail "python3 not found. Install it with: sudo pacman -S python"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' || fail "Python 3.10+ is required"

say "Creating virtual environment"
[ -d "$VENV" ] || python3 -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
say "Installing dependencies (PySide6, keyring, requests)"
"$VENV/bin/python" -m pip install --quiet -r "$APP_DIR/requirements.txt"

say "Creating data directories"
mkdir -p "$DATA_DIR" "$STATE_DIR" "$APPS_DIR" "$ICON_DIR"
chmod 700 "$DATA_DIR" "$STATE_DIR"

say "Initializing database (existing data is preserved; upgrades back it up first)"
( cd "$APP_DIR" && "$VENV/bin/python" -c 'from nexus.config import DB_PATH, ensure_dirs; ensure_dirs()
from nexus.database.db import Database; d = Database(DB_PATH); print("    database:", DB_PATH, "schema v%d" % d.version); d.close()' )

say "Checking the system keyring"
( cd "$APP_DIR" && "$VENV/bin/python" -c 'from nexus.integrations import secrets as s
print("    keyring:", s.backend_name(), "(ok)" if s.available() else "(NOT available: install/unlock gnome-keyring or KeePassXC)")' )

say "Installing icon and launcher"
install -m 644 "$APP_DIR/nexus/assets/icons/nexus.svg" "$ICON_DIR/nexus.svg"
chmod +x "$APP_DIR/launch.sh" "$APP_DIR/uninstall.sh"
sed -e "s|@EXEC@|$APP_DIR/launch.sh|g" -e "s|@ICON@|$ICON_DIR/nexus.svg|g" \
  "$APP_DIR/packaging/nexus.desktop" > "$DESKTOP"
chmod 644 "$DESKTOP"
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q "${ICON_DIR%/scalable/apps}" >/dev/null 2>&1 || true

trap - ERR
say "NEXUS installed."
echo "    Launch: $APP_DIR/launch.sh   (or search \"NEXUS\" in the Omarchy launcher, Super+Space)"
echo "    Launcher: $DESKTOP"
