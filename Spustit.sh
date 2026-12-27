#!/usr/bin/env bash
set -uo pipefail

SLOZKA="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$SLOZKA" || exit 1
PY="$SLOZKA/.venv-linux/bin/python"
unset PYTHONHOME PYTHONPATH
export PYTHONNOUSERSITE=1

if [ ! -f "$SLOZKA/instalace.py" ] || [ ! -f "$SLOZKA/whisper_app.py" ]; then
    echo "CHYBA: Vedle tohoto souboru chybí zbytek aplikace. Rozbal celý ZIP a spusť Spustit.sh z rozbalené složky."
    exit 1
fi

kontrola() { # 0 = vše v pořádku, 3 = chybí jen přepis řeči, 1 = nejde spustit
    [ -x "$PY" ] || return 1
    "$PY" "$SLOZKA/instalace.py" --zkontroluj >/dev/null 2>&1
    case $? in 0) return 0 ;; 3) return 3 ;; *) return 1 ;; esac
}

# Při dvojkliku ve správci souborů není vidět průběh; otevři kvůli němu terminál
v_terminalu() {
    [ "$#" -eq 0 ] || return 1 # s parametry ji volá skript nebo člověk z příkazové řádky
    [ -t 1 ] || [ -n "${WHISPER_V_TERMINALU:-}" ] && return 1
    [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] || return 1
    export WHISPER_V_TERMINALU=1
    local t
    for t in "x-terminal-emulator -e" "gnome-terminal --wait --" "ptyxis --" "kgx --" "konsole -e" "xfce4-terminal -x" "xterm -e"; do
        # shellcheck disable=SC2086
        command -v "${t%% *}" >/dev/null 2>&1 && exec $t bash "$SLOZKA/Spustit.sh"
    done
    return 1
}

kontrola; STAV=$?
if [ "$STAV" -ne 0 ]; then
    v_terminalu "$@"
    bash "$SLOZKA/Instalovat_Linux.sh"
    kontrola; STAV=$?
    if [ "$STAV" -eq 1 ]; then
        echo ""
        echo "Aplikaci se nepodařilo připravit. Důvod je napsaný výše (podrobně v instalace.log)."
        [ -t 0 ] && read -r -p "Stiskni Enter pro zavření..." _
        exit 1
    fi
    [ "$STAV" -eq 3 ] && echo "Stahování videí bude fungovat, přepis řeči zatím ne."
fi

exec "$PY" "$SLOZKA/whisper_app.py" "$@"
