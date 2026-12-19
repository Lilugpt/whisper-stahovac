#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pomocný skript pro volitelné zabalení aplikace do samostatné přenosné složky (dist/Whisper-Stahovac)
pomocí PyInstalleru — na cílovém počítači (Windows nebo Linux) pak není potřeba ani Python.

Použití:
    pip install pyinstaller
    python build_exe.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    sep = ";" if sys.platform == "win32" else ":"
    icon = ROOT / "assets" / ("app_icon.ico" if sys.platform == "win32" else "app_icon.png")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        "Whisper-Stahovac",
        "--add-data",
        f"{ROOT / 'assets'}{sep}assets",
        "--collect-all",
        "yt_dlp",
        "--collect-all",
        "imageio_ffmpeg",
        "--collect-all",
        "curl_cffi",
    ]
    cfg = ROOT / "config.json"
    if cfg.is_file():
        cmd += ["--add-data", f"{cfg}{sep}."]
    if icon.is_file():
        cmd += ["--icon", str(icon)]
    cmd.append(str(ROOT / "whisper_app.py"))

    print("Spouštím:", " ".join(cmd))
    return subprocess.call(cmd, cwd=str(ROOT), env=os.environ.copy())


if __name__ == "__main__":
    sys.exit(main())
