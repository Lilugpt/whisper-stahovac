#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$SCRIPT_DIR"

VENV_DIR="$SCRIPT_DIR/.venv-linux"
INSTALL_WHISPER=1
for arg in "$@"; do
    case "$arg" in
        --bez-whisper|--no-whisper)
            INSTALL_WHISPER=0
            ;;
    esac
done

echo "==============================================================="
echo "  Whisper Stahovač & Přepisovač — Instalace pro Linux"
echo "==============================================================="
echo ""

# Najdi Python 3.10+
PYTHON_BIN=""
for cand in python3 python3.13 python3.12 python3.11 python3.10; do
    if command -v "$cand" >/dev/null 2>&1; then
        if "$cand" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1; then
            PYTHON_BIN="$(command -v "$cand")"
            break
        fi
    fi
done

if [ -z "$PYTHON_BIN" ]; then
    echo "CHYBA: Nebyl nalezen Python 3.10 nebo novější."
    echo "Nainstaluj ho např.: sudo apt update && sudo apt install -y python3 python3-venv python3-pip"
    exit 1
fi

echo "Používám Python: $PYTHON_BIN ($("$PYTHON_BIN" --version))"

# Ověř, zda stávající .venv-linux funguje (po přesunu složky na jiný PC může být neplatné)
if [ -d "$VENV_DIR" ]; then
    if ! "$VENV_DIR/bin/python" -c "import sys" >/dev/null 2>&1; then
        echo "Stávající .venv-linux je po přesunu neplatné — vytvářím nové..."
        rm -rf "$VENV_DIR"
    fi
fi

if [ ! -d "$VENV_DIR" ]; then
    echo "Vytvářím přenosné prostředí .venv-linux..."
    if ! "$PYTHON_BIN" -m venv "$VENV_DIR"; then
        echo "CHYBA: Nepodařilo se vytvořit virtuální prostředí (chybí balíček python3-venv?)."
        echo "Zkus: sudo apt install -y python3-venv"
        exit 1
    fi
fi

VENV_PY="$VENV_DIR/bin/python"
echo "Aktualizuji pip..."
"$VENV_PY" -m pip install --upgrade pip wheel setuptools

echo "Instaluji základní knihovny (PyQt6, yt-dlp, imageio-ffmpeg, curl_cffi, tqdm)..."
"$VENV_PY" -m pip install -r "$SCRIPT_DIR/requirements.txt"

if [ "$INSTALL_WHISPER" -eq 1 ]; then
    echo ""
    if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
        echo "Detekována NVIDIA GPU — instaluji PyTorch s CUDA podporou..."
        "$VENV_PY" -m pip install torch --index-url https://download.pytorch.org/whl/cu124 || \
            "$VENV_PY" -m pip install torch
    else
        echo "NVIDIA GPU nebyla detekována — instaluji PyTorch (CPU)..."
        "$VENV_PY" -m pip install torch --index-url https://download.pytorch.org/whl/cpu || \
            "$VENV_PY" -m pip install torch
    fi
    echo "Instaluji openai-whisper..."
    "$VENV_PY" -m pip install -r "$SCRIPT_DIR/requirements-whisper.txt"
else
    echo "Přeskakuji instalaci Whisper/PyTorch (--bez-whisper). Stahování videí/MP3 bude plně funkční."
fi

echo ""
echo "Ověřuji instalaci:"
"$VENV_PY" "$SCRIPT_DIR/whisper_app.py" --check
echo ""
echo "Hotovo! Aplikaci teď spustíš přes ./Spustit.sh"
