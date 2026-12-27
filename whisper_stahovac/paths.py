# -*- coding: utf-8 -*-
"""
Přenositelné cesty, konfigurace (Linux ↔ Windows), detekce ffmpeg / yt-dlp / JS runtimes
a správa cache modelů Whisperu.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# === EXE / PyInstaller / Nuitka detekce ===
IS_FROZEN = (
    getattr(sys, "frozen", False)
    or globals().get("__compiled__", False)
    or hasattr(sys, "_MEIPASS")
)

# Windows: skryje černá cmd okna při subprocess voláních
SUBPROCESS_FLAGS: Dict[str, Any] = {}
if sys.platform == "win32":
    SUBPROCESS_FLAGS["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    _si = subprocess.STARTUPINFO()
    _si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    _si.wShowWindow = 0  # SW_HIDE
    SUBPROCESS_FLAGS["startupinfo"] = _si

# === Formáty a domény ===
AUDIO_FORMATS = (
    "*.mp3 *.wav *.m4a *.flac *.ogg *.wma *.aac *.opus *.ac3 "
    "*.dts *.aiff *.ape *.mka *.amr *.ra *.rm"
)
VIDEO_FORMATS = (
    "*.mp4 *.avi *.mkv *.mov *.webm *.wmv *.vob *.m2ts *.mts "
    "*.ts *.flv *.3gp *.mpg *.mpeg *.divx *.asf *.rmvb *.ogv *.m4v"
)
MEDIA_EXTS = {
    tok.lstrip("*").lower() for tok in (AUDIO_FORMATS + " " + VIDEO_FORMATS).split()
}
PLAYER_VIDEO_EXTS = {
    tok.lstrip("*").lower() for tok in VIDEO_FORMATS.split()
}

# Pořadí ROZHODUJE o kvalitě YouTube formátů!
# "default" = cesty, které si volí samo yt-dlp a s každou aktualizací je mění podle YouTube.
# Pevně daný seznam časem zastará, proto je až jako záloha.
YT_CLIENTS = ("default", "visionos", "android_vr", "web_embedded", "android", "ios", "mweb", "web")
AUTO_UPDATE_PACKAGES = [
    # S doplňky: yt-dlp-ejs musí mít přesně verzi, kterou nový yt-dlp čeká
    ("yt-dlp[default,curl-cffi,deno]", "yt_dlp"),
    ("imageio-ffmpeg", "imageio_ffmpeg"),
    ("openai-whisper", "whisper"),
]
NO_DEPS_UPDATE = {"openai-whisper"}

_CONFIG_NAME = "config.json"
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:[/\\]")

_FFMPEG_CACHE: Optional[str] = None
_CURL_CFFI_STATE: Optional[Tuple[bool, Any]] = None


def get_app_dir() -> Path:
    """Vrátí kořenovou složku přenositelné aplikace."""
    if IS_FROZEN:
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bin_dir() -> Path:
    return get_app_dir() / "bin"


def get_assets_dir() -> Path:
    """Vrátí složku assets (v PyInstaller 6+ preferuje lokální vedle .exe, jinak _MEIPASS/assets)."""
    local = get_app_dir() / "assets"
    if local.is_dir():
        return local
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "assets"
        if bundled.is_dir():
            return bundled
    return local


def get_cli_python() -> str:
    """Vrátí konzolový Python (na Windows nahradí pythonw.exe vedlejším python.exe,
    aby subprocessy jako pip nebo yt-dlp vracely stdout/stderr)."""
    exe = Path(sys.executable)
    if sys.platform == "win32" and exe.name.lower() == "pythonw.exe":
        cand = exe.with_name("python.exe")
        if cand.is_file():
            return str(cand)
    return sys.executable


def get_ordered_yt_clients(preferred: str = "") -> Tuple[str, ...]:
    """Vrátí YouTube klienty s naposledy funkčním klientem na prvním místě."""
    pref = (preferred or "").strip()
    if pref and pref in YT_CLIENTS:
        return (pref,) + tuple(c for c in YT_CLIENTS if c != pref)
    return YT_CLIENTS


def get_models_dir() -> Path:
    return get_app_dir() / "models" / "whisper"


def default_output_dir() -> Path:
    return get_app_dir() / "outputs"


def _is_dir_writable(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f".write_test_{os.getpid()}.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _user_fallback_config_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "WhisperStahovac"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "whisper-stahovac"


def get_config_path() -> Path:
    """Preferuje config.json přímo ve složce aplikace (přenositelnost).
    Pokud je složka aplikace jen pro čtení, použije uživatelský profil OS."""
    app_dir = get_app_dir()
    if _is_dir_writable(app_dir):
        return app_dir / _CONFIG_NAME
    fallback_dir = _user_fallback_config_dir()
    fallback_dir.mkdir(parents=True, exist_ok=True)
    return fallback_dir / _CONFIG_NAME


def is_foreign_os_path(raw: str, platform_name: Optional[str] = None) -> bool:
    """Rozpozná absolutní cestu z jiného OS (např. C:\\... na Linuxu nebo /home/... na Windows)."""
    if not raw:
        return False
    plat = platform_name or sys.platform
    if plat != "win32":
        return bool(_WINDOWS_DRIVE_RE.match(raw))
    # Na Windows: POSIX absolutní cesta začínající jedním lomítkem (ne UNC //server/share)
    if raw.startswith("/") and not raw.startswith("//"):
        return True
    return False


def to_portable_path(path_value: str | Path, app_dir: Optional[Path] = None) -> str:
    """Pokud cesta leží uvnitř složky aplikace, uloží ji jako relativní POSIX cestu.
    Díky tomu funguje stejný config.json na Linuxu, Windows i USB flashce."""
    raw = str(path_value or "").strip()
    if not raw:
        return ""
    if is_foreign_os_path(raw):
        return ""
    base = (app_dir or get_app_dir()).resolve()
    try:
        p = Path(raw)
        if not p.is_absolute():
            p = (base / raw.replace("\\", "/")).resolve()
        else:
            p = p.resolve()
        rel = p.relative_to(base)
        return rel.as_posix() or "."
    except (ValueError, OSError):
        return raw


def resolve_portable_path(
    raw: str,
    default: Optional[Path],
    *,
    must_exist: bool = False,
    app_dir: Optional[Path] = None,
    platform_name: Optional[str] = None,
) -> Optional[Path]:
    """Převede cestu z config.json na platnou absolutní cestu pro aktuální OS."""
    val = str(raw or "").strip()
    if not val:
        return default
    if is_foreign_os_path(val, platform_name=platform_name):
        return default

    base = (app_dir or get_app_dir()).resolve()
    # Normalizace separátorů pro relativní cesty uložené s / nebo \
    if not _WINDOWS_DRIVE_RE.match(val) and not val.startswith(("/", "\\")):
        candidate = (base / val.replace("\\", "/")).resolve()
    else:
        candidate = Path(val).expanduser()

    if must_exist and not candidate.exists():
        return default
    return candidate


def default_config() -> Dict[str, Any]:
    bg_rel = ""
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
        cand = get_assets_dir() / f"background{ext}"
        if cand.is_file():
            bg_rel = f"assets/background{ext}"
            break
    return {
        "model": "small",
        "language": "Czech",
        "output_dir": "outputs",
        "export_txt": True,
        "export_srt": True,
        "export_vtt": False,
        "export_json": False,
        "last_dir": "",
        "yt_download_video": True,
        "yt_download_audio": True,
        "yt_download_playlist": False,
        "cookies_browser": "Žádné",
        "preferred_yt_client": "",
        "bg_path": bg_rel,
        "theme": "Zelená",
        "last_update_check": "",
        "gallery_cleared_at": 0.0,
        "player_volume": 80,
        "player_speed": "1.0x",
    }


def load_config(config_path: Optional[Path] = None) -> Dict[str, Any]:
    cfg = default_config()
    path = config_path or get_config_path()
    try:
        if path.is_file():
            saved = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                cfg.update(saved)
    except Exception:
        pass

    # Převod output_dir na platnou cestu aktuálního OS
    resolved_out = resolve_portable_path(str(cfg.get("output_dir") or ""), default_output_dir())
    cfg["output_dir"] = str(resolved_out)

    # last_dir musí existovat, jinak bezpečný fallback
    raw_last = str(cfg.get("last_dir") or "").strip()
    if raw_last:
        resolved_last = resolve_portable_path(raw_last, None, must_exist=True)
        cfg["last_dir"] = str(resolved_last) if resolved_last is not None and resolved_last.is_dir() else ""
    else:
        cfg["last_dir"] = ""

    # bg_path: rozbalí relativní cestu vůči aplikaci; cizí neexistující cestu vyčistí
    raw_bg = str(cfg.get("bg_path") or "").strip()
    if raw_bg:
        resolved_bg = resolve_portable_path(raw_bg, None, must_exist=True)
        cfg["bg_path"] = str(resolved_bg) if resolved_bg is not None and resolved_bg.is_file() else ""
    else:
        cfg["bg_path"] = ""

    return cfg


def save_config(config: Dict[str, Any], config_path: Optional[Path] = None) -> None:
    path = config_path or get_config_path()
    to_save = dict(config)
    # Cesty uvnitř složky aplikace ukládáme relativně pro 100% přenositelnost
    if to_save.get("output_dir"):
        to_save["output_dir"] = to_portable_path(to_save["output_dir"])
    if to_save.get("bg_path"):
        to_save["bg_path"] = to_portable_path(to_save["bg_path"])
    if to_save.get("last_dir"):
        to_save["last_dir"] = to_portable_path(to_save["last_dir"])
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(to_save, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def import_portable_background(src_path: str) -> str:
    """Zkopíruje vybraný obrázek pozadí do assets/background.<ext> (pokud lze zapisovat),
    aby se pozadí přeneslo spolu s aplikací mezi Linuxem a Windows."""
    src = Path(src_path).resolve()
    if not src.is_file():
        return ""
    assets_dir = get_assets_dir()
    if _is_dir_writable(assets_dir):
        ext = src.suffix.lower() or ".jpg"
        target = assets_dir / f"background{ext}"
        try:
            # Smaž případné předchozí background.* s jinou příponou
            for old in assets_dir.glob("background.*"):
                if old.resolve() != target.resolve():
                    old.unlink(missing_ok=True)
            if src != target.resolve():
                shutil.copy2(src, target)
            return str(target)
        except OSError:
            pass
    return str(src)


def _prepend_to_path(directory: str) -> None:
    if not directory:
        return
    current = os.environ.get("PATH", "")
    parts = current.split(os.pathsep) if current else []
    norm = os.path.normcase(os.path.normpath(directory))
    if not any(os.path.normcase(os.path.normpath(p)) == norm for p in parts if p):
        os.environ["PATH"] = directory + (os.pathsep + current if current else "")


def _ensure_ffmpeg_alias(ffmpeg_real: str) -> str:
    """Zajistí, že v PATH existuje spustitelný soubor přesně pojmenovaný `ffmpeg` / `ffmpeg.exe`.
    OpenAI Whisper i yt-dlp vyžadují přesný název `ffmpeg(.exe)`, zatímco `imageio-ffmpeg`
    dodává soubor typu `ffmpeg-win64-v4.2.2.exe`. Vrací cestu k čistě pojmenovanému ffmpeg."""
    exe_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    src = Path(ffmpeg_real)
    if src.name.lower() == exe_name:
        _prepend_to_path(str(src.parent))
        return ffmpeg_real

    which_existing = shutil.which("ffmpeg")
    if which_existing and Path(which_existing).name.lower() == exe_name:
        return which_existing

    # Vytvoří přenositelný shim pojmenovaný přesně ffmpeg(.exe) v temp složce
    shim_dir = Path(tempfile.gettempdir()) / "whisper_stahovac_bin"
    try:
        shim_dir.mkdir(parents=True, exist_ok=True)
        shim = shim_dir / exe_name
        need_create = not shim.exists()
        if not need_create and shim.is_symlink():
            try:
                need_create = shim.resolve() != src.resolve()
            except OSError:
                need_create = True
        if need_create:
            shim.unlink(missing_ok=True)
            if sys.platform != "win32":
                try:
                    shim.symlink_to(src)
                except OSError:
                    shutil.copy2(src, shim)
                    shim.chmod(0o755)
            else:
                shutil.copy2(src, shim)
        _prepend_to_path(str(shim_dir))
        if shim.is_file():
            return str(shim)
    except OSError:
        _prepend_to_path(str(src.parent))
    return ffmpeg_real


def get_ffmpeg_exe(refresh: bool = False) -> Optional[str]:
    """Jednotná detekce ffmpeg pro yt-dlp, převod MP3, extrakci WAV, náhledy i Whisper.
    Pořadí: <APP_DIR>/bin/ffmpeg(.exe) → <APP_DIR>/ffmpeg(.exe) → systémový PATH → imageio-ffmpeg."""
    global _FFMPEG_CACHE
    if _FFMPEG_CACHE and not refresh and os.path.isfile(_FFMPEG_CACHE):
        return _FFMPEG_CACHE

    exe_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    candidates = [
        get_bin_dir() / exe_name,
        get_app_dir() / exe_name,
    ]
    found: Optional[str] = None
    for cand in candidates:
        if cand.is_file():
            found = str(cand)
            break

    if not found:
        found = shutil.which("ffmpeg")

    if not found:
        try:
            import imageio_ffmpeg  # type: ignore
            found = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            found = None

    if found:
        effective = _ensure_ffmpeg_alias(found)
        os.environ["IMAGEIO_FFMPEG_EXE"] = effective
        _prepend_to_path(os.path.dirname(effective))
        _FFMPEG_CACHE = effective
        return effective
    return None


_CERTIFIKATY_HOTOVE = False


def zajisti_certifikaty() -> None:
    """Přidá k certifikátům systému ještě ty z balíčku certifi. Na čerstvých Windows a u vlastního
    Pythonu na Linuxu jinak stahování modelu Whisperu končí chybou CERTIFICATE_VERIFY_FAILED.
    Systémové zůstávají, protože přes ně fungují antiviry a firemní sítě."""
    global _CERTIFIKATY_HOTOVE
    if _CERTIFIKATY_HOTOVE:
        return
    _CERTIFIKATY_HOTOVE = True
    try:
        import ssl
        import certifi  # type: ignore
        puvodni = ssl._create_default_https_context
        # Obsah místo cesty: složka s háčky (C:\\Users\\Jiří) pak nemůže vadit
        certifikaty = Path(certifi.where()).read_text(encoding="utf-8")

        def _kontext(*args, **kwargs):
            ctx = puvodni(*args, **kwargs)
            ctx.load_verify_locations(cadata=certifikaty)
            return ctx

        ssl._create_default_https_context = _kontext
    except Exception:
        pass


def init_runtime_environment() -> Optional[str]:
    """Inicializuje PATH pro lokální binárky v bin/, certifikáty a zajistí ffmpeg."""
    zajisti_certifikaty()
    bin_dir = get_bin_dir()
    if bin_dir.is_dir():
        _prepend_to_path(str(bin_dir))
    return get_ffmpeg_exe()


def get_yt_dlp_cmd() -> List[str]:
    names = ("yt-dlp.exe", "yt-dlp") if sys.platform == "win32" else ("yt-dlp",)
    search_dirs = [
        get_bin_dir(),
        get_app_dir(),
        Path(sys.executable).resolve().parent,
    ]
    for base in search_dirs:
        for name in names:
            cand = base / name
            if cand.is_file():
                return [str(cand)]
    return [get_cli_python(), "-m", "yt_dlp"]


def get_js_runtimes() -> Dict[str, dict]:
    """Pomocník (JS runtime), bez kterého yt-dlp nepřečte část videí z YouTube.
    Pořadí: <APP_DIR>/bin/deno → deno nainstalované s aplikací → deno, node a bun ze systému."""
    exe_name = "deno.exe" if sys.platform == "win32" else "deno"
    found: Dict[str, dict] = {}
    for folder in (get_bin_dir(), Path(sysconfig.get_path("scripts"))):
        if (folder / exe_name).is_file():
            found["deno"] = {"path": str(folder / exe_name)}
            break
    for rt in ("deno", "node", "bun"):
        path = shutil.which(rt)
        if path and rt not in found:
            found[rt] = {"path": path}
    return found


def check_curl_cffi() -> Tuple[bool, Any]:
    """Ověří dostupnost curl_cffi pro TLS impersonaci prohlížeče v yt-dlp."""
    global _CURL_CFFI_STATE
    if _CURL_CFFI_STATE is not None:
        return _CURL_CFFI_STATE
    try:
        import curl_cffi  # noqa: F401  # type: ignore
        from yt_dlp import ImpersonateTarget  # type: ignore
        _CURL_CFFI_STATE = (True, ImpersonateTarget("chrome"))
    except Exception:
        _CURL_CFFI_STATE = (False, None)
    return _CURL_CFFI_STATE


def get_whisper_download_root(model_size: str) -> Optional[str]:
    """Rozhodne, odkud načíst / kam stáhnout Whisper model:
    1. Pokud už existuje v přenositelné složce <APP_DIR>/models/whisper → použij ji.
    2. Pokud už existuje v systémové cache ~/.cache/whisper → použij ji (nestahuj 2×).
    3. Jinak pokud je <APP_DIR> zapisovatelná → ukládej do <APP_DIR>/models/whisper (přenositelnost!)."""
    portable_dir = get_models_dir()
    model_aliases = {
        "turbo": "large-v3-turbo.pt",
        "large": "large-v3.pt",
    }
    expected_file = model_aliases.get(model_size, f"{model_size}.pt")

    if (portable_dir / expected_file).is_file():
        return str(portable_dir)

    user_cache = Path.home() / ".cache" / "whisper"
    if (user_cache / expected_file).is_file():
        return None  # Výchozí cache Whisperu

    if _is_dir_writable(get_app_dir()):
        try:
            portable_dir.mkdir(parents=True, exist_ok=True)
            return str(portable_dir)
        except OSError:
            pass
    return None


def format_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f}s"
    if seconds < 3600:
        m = int(seconds // 60)
        s = int(seconds % 60)
        return f"{m}m {s}s"
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    return f"{h}h {m}m"


def is_online() -> bool:
    try:
        with socket.create_connection(("pypi.org", 443), timeout=3):
            return True
    except Exception:
        return False


def open_path_in_file_manager(path: str) -> None:
    """Otevře soubor (na Windows vybraný) nebo složku v nativním správci souborů."""
    if not path:
        return
    p = Path(path)
    target_dir = str(p if p.is_dir() else p.parent)
    try:
        if sys.platform == "win32":
            if p.is_file():
                subprocess.Popen(["explorer", "/select,", os.path.normpath(str(p))])
            else:
                subprocess.Popen(["explorer", os.path.normpath(target_dir)])
        elif sys.platform == "darwin":
            if p.is_file():
                subprocess.Popen(["open", "-R", str(p)])
            else:
                subprocess.Popen(["open", target_dir])
        else:
            if shutil.which("xdg-open"):
                subprocess.Popen(["xdg-open", target_dir])
            else:
                from PyQt6.QtCore import QUrl
                from PyQt6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl.fromLocalFile(target_dir))
    except Exception:
        pass


def open_path_externally(path: str) -> None:
    """Otevře mediální soubor v výchozím systémovém přehrávači."""
    if not path:
        return
    try:
        if sys.platform == "win32":
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            if shutil.which("xdg-open"):
                subprocess.Popen(["xdg-open", path])
            else:
                from PyQt6.QtCore import QUrl
                from PyQt6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
    except Exception:
        pass
