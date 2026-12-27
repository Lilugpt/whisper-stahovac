# -*- coding: utf-8 -*-
"""
Automatická i ruční aktualizace yt-dlp a nainstalovaných mediálních knihoven na pozadí.
Bezpečné pro Linux PEP 668 i Windows pythonw.exe / venv / frozen režim.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from .paths import (
    AUTO_UPDATE_PACKAGES,
    IS_FROZEN,
    NO_DEPS_UPDATE,
    SUBPROCESS_FLAGS,
    get_cli_python,
    get_yt_dlp_cmd,
    is_online,
)


def _is_externally_managed_system_python() -> bool:
    """Na moderním Linuxu (Debian/Parrot/Ubuntu) brání PEP 668 zápisu pipu mimo .venv."""
    if sys.platform == "win32":
        return False
    in_venv = (sys.prefix != sys.base_prefix) or hasattr(sys, "real_prefix")
    if in_venv:
        return False
    stdlib_dir = Path(sys.base_prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
    return (stdlib_dir / "EXTERNALLY-MANAGED").is_file()


class AutoUpdaterThread(QThread):
    log_signal = pyqtSignal(str)
    # True = kontrola skutečně proběhla online (uložit datum), False = offline/přeskočeno
    update_checked = pyqtSignal(bool)

    def run(self):
        if IS_FROZEN:
            self.log_signal.emit("✅ Auto-updater: přenosný EXE mód")
            if not is_online():
                self.log_signal.emit("   📵 Offline, přeskakuji")
                self.update_checked.emit(False)
                return
            cmd = get_yt_dlp_cmd()
            ytdlp_exe = cmd[0] if len(cmd) == 1 else None
            if ytdlp_exe:
                try:
                    r = subprocess.run(
                        [ytdlp_exe, "--update"],
                        capture_output=True,
                        text=True,
                        timeout=30,
                        **SUBPROCESS_FLAGS,
                    )
                    if r.returncode == 0:
                        self.log_signal.emit("   ✅ yt-dlp: aktuální")
                    else:
                        self.log_signal.emit("   ✔ yt-dlp: už je aktuální")
                except Exception:
                    self.log_signal.emit("   ✔ yt-dlp: přeskočeno")
            self.update_checked.emit(True)
            return

        if not is_online():
            self.log_signal.emit("📵 Auto-updater: offline, přeskakuji aktualizace")
            self.update_checked.emit(False)
            return

        if _is_externally_managed_system_python():
            self.log_signal.emit("ℹ️ Auto-updater: systémový Python (PEP 668) — pro auto-update spusť přes Spustit.sh (.venv)")
            self.update_checked.emit(False)
            return

        py_exe = get_cli_python()
        self.log_signal.emit("🔄 Auto-updater: kontroluji aktualizace (yt-dlp…)")
        updated, failed = [], []
        for requirement, module_name in AUTO_UPDATE_PACKAGES:
            pip_name = requirement.split("[", 1)[0]
            if pip_name != "yt-dlp" and importlib.util.find_spec(module_name) is None:
                continue
            try:
                ver_before = self._get_version(py_exe, pip_name)
                cmd = [py_exe, "-m", "pip", "install", "--upgrade", requirement]
                if pip_name in NO_DEPS_UPDATE:
                    # KRITICKÉ: openai-whisper táhne torch. Bez --no-deps by pip přepsal CUDA torch CPU verzí!
                    cmd.append("--no-deps")
                r = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=180,
                    **SUBPROCESS_FLAGS,
                )
                if r.returncode == 0:
                    ver_after = self._get_version(py_exe, pip_name)
                    if ver_before and ver_after and ver_before != ver_after:
                        updated.append(f"{pip_name} {ver_before}→{ver_after}")
                        self.log_signal.emit(f"   ✅ {pip_name}: {ver_before} → {ver_after}")
                    else:
                        self.log_signal.emit(f"   ✔ {pip_name}: aktuální ({ver_after or '?'})")
                else:
                    failed.append(pip_name)
                    self.log_signal.emit(f"   ⚠️ {pip_name}: update selhal")
            except subprocess.TimeoutExpired:
                failed.append(pip_name)
                self.log_signal.emit(f"   ⏱ {pip_name}: timeout")
            except Exception as e:
                failed.append(pip_name)
                self.log_signal.emit(f"   ❌ {pip_name}: {e}")

        if updated:
            self.log_signal.emit(f"🎉 Auto-updater: aktualizováno {len(updated)}: {', '.join(updated)}")
        else:
            self.log_signal.emit("✅ Auto-updater: vše je aktuální")
        if failed:
            self.log_signal.emit(f"⚠️ Auto-updater: selhalo: {', '.join(failed)}")
        self.update_checked.emit(True)

    @staticmethod
    def _get_version(py_exe: str, pip_name: str) -> str:
        try:
            r = subprocess.run(
                [py_exe, "-m", "pip", "show", pip_name],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                **SUBPROCESS_FLAGS,
            )
            for line in r.stdout.splitlines():
                if line.lower().startswith("version:"):
                    return line.split(":", 1)[1].strip()
        except Exception:
            pass
        return ""
