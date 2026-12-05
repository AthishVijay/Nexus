#!/usr/bin/env bash
# Remove NEXUS's launcher, icon and virtual environment. Never touches your data unless you explicitly ask.
set -uo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/nexus"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/nexus"
DESKTOP="${XDG_DATA_HOME:-$HOME/.local/share}/applications/nexus.desktop"
ICON="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/nexus.svg"

echo "This removes the NEXUS launcher, icon and virtual environment:"
echo "  $DESKTOP"
echo "  $ICON"
echo "  $APP_DIR/.venv"
echo "Your database and settings in $DATA_DIR are KEPT."
read -r -p "Continue? [y/N] " ans
[[ "$ans" =~ ^[Yy]$ ]] || { echo "Cancelled."; exit 0; }

rm -f "$DESKTOP" "$ICON"
rm -rf "$APP_DIR/.venv"
command -v update-desktop-database >/dev/null && update-desktop-database "$(dirname "$DESKTOP")" >/dev/null 2>&1 || true
echo "Removed application files."
echo
echo "Your data was not deleted:"
echo "  Database & settings: $DATA_DIR"
echo "  Logs:                $STATE_DIR"
echo "To delete it yourself later:  rm -rf \"$DATA_DIR\" \"$STATE_DIR\""
echo
echo "Stored credentials live in your system keyring (service \"nexus-command-center\")."
echo "To remove them, open NEXUS → Settings → Privacy → Disconnect before uninstalling, or run:"
echo "  secret-tool clear service nexus-command-center"
echo "(or delete the entries in Seahorse / KeePassXC)."
echo "The source folder $APP_DIR was left in place; delete it manually if you no longer need it."
