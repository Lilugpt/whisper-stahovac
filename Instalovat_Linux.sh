#!/usr/bin/env bash
# Připraví aplikaci do její vlastní složky (.venv-linux, případně python-linux).
# Všechno ostatní dělá společná instalace.py. Odinstalace = smazat složku aplikace.
set -uo pipefail

SLOZKA="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$SLOZKA" || exit 1
VENV="$SLOZKA/.venv-linux"
VLASTNI="$SLOZKA/python-linux"
unset PYTHONHOME PYTHONPATH
export PYTHONNOUSERSITE=1

if [ ! -f "$SLOZKA/instalace.py" ]; then
    echo "CHYBA: Vedle tohoto souboru chybí zbytek aplikace. Rozbal celý ZIP a spusť Spustit.sh z rozbalené složky."
    exit 1
fi

echo "==============================================================="
echo "  Whisper Stahovač — příprava při prvním spuštění"
echo "  Stáhne se všechno potřebné: 1 GB, s kartou NVIDIA asi 3,5 GB."
echo "==============================================================="
echo ""

vyhovuje() {
    "$1" -c 'import sys, venv, ensurepip, ssl, ctypes; sys.exit(not ((3, 11) <= sys.version_info[:2] <= (3, 14) and sys.maxsize > 2**32))' >/dev/null 2>&1
}

stahni() { # adresa soubor
    if command -v curl >/dev/null 2>&1; then
        curl -L --fail --retry 4 --connect-timeout 20 -# -o "$2" "$1"
    elif command -v wget >/dev/null 2>&1; then
        wget -q --show-progress --progress=bar:force --tries=4 -O "$2" "$1"
    else
        echo "CHYBA: Chybí program curl i wget. Doplň jeden z nich, například: sudo apt install -y curl"
        return 1
    fi
}

vlastni_python() {
    [ -x "$VLASTNI/bin/python3" ] && vyhovuje "$VLASTNI/bin/python3" && return 0
    local otisk
    case "$(uname -m)" in
        x86_64)  otisk=ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7 ;;
        aarch64) otisk=6ba18019c976442543df14609e3c8d32943a85dff417900cea3fc9290a61748d ;;
        *) echo "CHYBA: Pro procesor $(uname -m) hotový Python nemám. Nainstaluj Python 3.11 nebo novější."; return 1 ;;
    esac
    echo "Vhodný Python v systému není, stahuji vlastní do složky aplikace (32 MB)..."
    local docasna="$SLOZKA/python-linux.tmp"
    rm -rf "$docasna" "$VLASTNI"
    mkdir -p "$docasna" || return 1
    stahni "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-$(uname -m)-unknown-linux-gnu-install_only_stripped.tar.gz" \
        "$docasna/python.tar.gz" \
        && echo "$otisk  $docasna/python.tar.gz" | sha256sum -c --quiet - \
        && tar -xzf "$docasna/python.tar.gz" -C "$docasna" \
        && mv "$docasna/python" "$VLASTNI"
    rm -rf "$docasna"
    [ -x "$VLASTNI/bin/python3" ] && vyhovuje "$VLASTNI/bin/python3"
}

# Po přesunu složky nebo povýšení systému může být staré prostředí nepoužitelné
if [ -e "$VENV" ] && ! "$VENV/bin/python" -c 'import sys, ssl; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
    echo "Staré prostředí .venv-linux už nefunguje, vytvářím nové..."
    rm -rf "$VENV"
fi

if [ ! -e "$VENV" ]; then
    PYTHON=""
    for kandidat in python3.13 python3.12 python3 python3.14 python3.11; do
        if command -v "$kandidat" >/dev/null 2>&1 && vyhovuje "$kandidat"; then
            PYTHON="$(command -v "$kandidat")"
            break
        fi
    done
    if [ -z "$PYTHON" ] || ! "$PYTHON" -m venv "$VENV"; then
        rm -rf "$VENV"
        if ! vlastni_python || ! "$VLASTNI/bin/python3" -m venv "$VENV"; then
            echo "CHYBA: Nepodařilo se připravit Python. Zkontroluj internet a spusť to znovu."
            exit 1
        fi
    fi
fi

"$VENV/bin/python" "$SLOZKA/instalace.py" "$@"
VYSLEDEK=$?
[ "$VYSLEDEK" -eq 0 ] && echo "Aplikaci spustíš přes ./Spustit.sh"
exit "$VYSLEDEK"
