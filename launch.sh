#!/usr/bin/env bash
# Launch NEXUS from its virtual environment.
APP_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PY="$APP_DIR/.venv/bin/python"
notify() { command -v notify-send >/dev/null && notify-send -a NEXUS "NEXUS" "$1"; echo "NEXUS: $1" >&2; }
if [ ! -x "$PY" ]; then
  notify "NEXUS isn't installed yet. Run $APP_DIR/install.sh"
  exit 1
fi
if ! "$PY" -c 'import PySide6, keyring, requests' 2>/dev/null; then
  notify "Some NEXUS dependencies are missing. Re-run $APP_DIR/install.sh"
  exit 1
fi
cd "$APP_DIR" || exit 1
exec "$PY" "$APP_DIR/main.py" "$@"
