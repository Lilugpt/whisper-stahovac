#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Whisper Stahovač & Přepisovač — hlavní přenositelný vstupní bod (Linux + Windows).

Spuštění GUI:
    python whisper_app.py

Diagnostika prostředí (bez GUI):
    python whisper_app.py --check

Rychlé stahování / přepis z příkazové řádky:
    python whisper_app.py --download "https://..." [--mp3-only] [--playlist] [--out ./outputs]
    python whisper_app.py --transcribe "cesta_nebo_url" [--model small] [--lang Czech] [--out ./outputs]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import multiprocessing
import os
import platform
import shutil
import sys
import traceback
from pathlib import Path

multiprocessing.freeze_support()


def _priprav_vystup() -> None:
    """Na Windows běží okno přes pythonw.exe, kde sys.stdout a sys.stderr vůbec nejsou.
    Knihovny, které do nich píšou (ukazatel průběhu při stahování modelu Whisperu), by spadly."""
    for proud in (sys.stdout, sys.stderr):
        try:  # výpis do souboru má na Windows kódování bez háčků a program by na nich spadl
            proud.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        vystup = open(Path(__file__).resolve().parent / "posledni-spusteni.log", "w",
                      encoding="utf-8", errors="replace", buffering=1)
    except OSError:
        vystup = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stdout or vystup
    sys.stderr = sys.stderr or vystup


def _oznam_pad() -> None:
    """Když se okno vůbec neotevře, řekni proč. Bez konzole by jinak nebylo vidět nic."""
    popis = traceback.format_exc()
    try:
        (Path(__file__).resolve().parent / "chyba.log").write_text(popis, encoding="utf-8")
    except OSError:
        pass
    print(popis, file=sys.stderr)
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            None,
            "Aplikaci se nepodařilo spustit.\n\n"
            "Spusť Instalovat_Windows.bat, doplní chybějící části.\n"
            "Když to nepomůže, pošli autorovi soubor chyba.log z této složky.\n\n"
            + popis.strip().splitlines()[-1][:300],
            "Whisper Stahovač", 0x10)


_priprav_vystup()


def _run_check() -> int:
    from whisper_stahovac import APP_NAME, APP_VERSION
    from whisper_stahovac.paths import (
        check_curl_cffi,
        get_app_dir,
        get_config_path,
        get_ffmpeg_exe,
        get_js_runtimes,
        init_runtime_environment,
    )

    init_runtime_environment()
    ffmpeg = get_ffmpeg_exe()
    curl_ok, _ = check_curl_cffi()

    def _has(mod: str) -> bool:
        return importlib.util.find_spec(mod) is not None

    cuda_info = "není"
    if _has("torch"):
        try:
            import torch  # type: ignore
            if torch.cuda.is_available():
                cuda_info = f"ANO ({torch.cuda.get_device_name(0)})"
            else:
                cuda_info = "CPU"
        except Exception as e:
            cuda_info = f"chyba ({e})"

    print(f"{APP_NAME} v{APP_VERSION}")
    print(f"OS:           {platform.system()} {platform.release()} ({sys.platform})")
    print(f"Python:       {sys.version.split()[0]} ({sys.executable})")
    print(f"Složka appky: {get_app_dir()}")
    print(f"Konfigurace:  {get_config_path()}")
    print(f"PyQt6:        {'OK' if _has('PyQt6') else 'CHYBÍ'}")
    print(f"QtMultimedia: {'OK' if _has('PyQt6.QtMultimedia') else 'chybí (použije se systémový přehrávač)'}")
    print(f"yt-dlp:       {'OK' if _has('yt_dlp') else 'CHYBÍ'}")
    print(f"curl_cffi:    {'OK' if curl_ok else 'volitelné (není)'}")
    print(f"ffmpeg:       {ffmpeg or 'CHYBÍ'}")
    print(f"ffmpeg v PATH:{shutil.which('ffmpeg') or 'ne'}")
    print(f"Pro YouTube:  {', '.join(get_js_runtimes().keys()) or 'CHYBÍ deno (část videí nepůjde stáhnout)'}")
    print(f"Whisper:      {'OK' if _has('whisper') else 'nenainstalován (stahování funguje i bez něj)'}")
    print(f"PyTorch/GPU:  {cuda_info}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="whisper_app.py",
        description="Whisper Stahovač & Přepisovač (Linux + Windows, přenositelný)",
    )
    parser.add_argument("--check", action="store_true", help="Vypíše diagnostiku prostředí a skončí")
    parser.add_argument("--download", metavar="URL", help="Stáhne video/audio z URL bez otevírání GUI")
    parser.add_argument("--transcribe", metavar="ZDROJ", help="Přepíše lokální soubor nebo URL pomocí Whisperu")
    parser.add_argument("--mp3-only", action="store_true", help="Stáhnout pouze MP3 audio")
    parser.add_argument("--video-only", action="store_true", help="Stáhnout pouze video (bez separátního MP3)")
    parser.add_argument("--playlist", action="store_true", help="Povolit stažení celého playlistu / profilu")
    parser.add_argument("--model", default="small", help="Model Whisperu (tiny/base/small/medium/large-v3/turbo)")
    parser.add_argument("--lang", default="Czech", help="Jazyk přepisu (Czech, Auto, English, ...)")
    parser.add_argument("--cookies", default="Žádné", help="Cookies z prohlížeče (Žádné, Chrome, Firefox, Edge, Brave, Chromium)")
    parser.add_argument("--out", default="", help="Výstupní složka")
    parser.add_argument("--no-update", action="store_true", help="Přeskočí automatickou kontrolu aktualizací při startu GUI")
    args = parser.parse_args(argv)

    if args.check:
        return _run_check()

    if args.download or args.transcribe:
        # Stejně jako okno aplikace začni naposledy funkčním YouTube klientem (zrychlí stahování)
        from whisper_stahovac.downloader import set_preferred_yt_client
        from whisper_stahovac.paths import load_config
        set_preferred_yt_client(str(load_config().get("preferred_yt_client") or ""))

    if args.download:
        from whisper_stahovac.downloader import download_media
        res = download_media(
            url=args.download,
            output_dir=args.out,
            download_video=not args.mp3_only,
            download_audio=not args.video_only,
            allow_playlist=True if args.playlist else None,
            cookies_browser=args.cookies,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("success") else 1

    if args.transcribe:
        from whisper_stahovac.downloader import transcribe_media
        res = transcribe_media(
            source=args.transcribe,
            model=args.model,
            language=args.lang,
            output_dir=args.out,
            cookies_browser=args.cookies,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("success") else 1

    # Standardní grafický režim (PyQt6)
    try:
        from PyQt6.QtWidgets import QApplication
        from whisper_stahovac.main_window import WhisperMainWindow

        app = QApplication(sys.argv)
        app.setStyle("Fusion")
        win = WhisperMainWindow(enable_auto_update=not args.no_update)
        win.show()
    except Exception:
        _oznam_pad()
        return 1
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
