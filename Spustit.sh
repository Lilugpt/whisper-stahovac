#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$SCRIPT_DIR"

VENV_PY="$SCRIPT_DIR/.venv-linux/bin/python"

# Pokud prostředí ještě neexistuje nebo přestalo fungovat po přesunu složky, samo se opraví
if [ ! -x "$VENV_PY" ] || ! "$VENV_PY" -c "import PyQt6, yt_dlp" >/dev/null 2>&1; then
    echo "Připravuji Linux prostředí (.venv-linux)..."
    bash "$SCRIPT_DIR/Instalovat_Linux.sh"
fi

exec "$VENV_PY" "$SCRIPT_DIR/whisper_app.py" "$@"
