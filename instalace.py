#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Whisper Stahovač — společná instalace pro Windows i Linux.

Spouští ji Instalovat_Windows.bat / Instalovat_Linux.sh (nebo samy Spustit.bat / Spustit.sh),
a to Pythonem z vlastní složky aplikace. Používá jen standardní knihovnu.

    python instalace.py                 doinstaluje všechno, co chybí, a vyzkouší to
    python instalace.py --bez-whisper   jen stahovač, bez přepisu řeči
    python instalace.py --zkontroluj    rychlá kontrola bez internetu (0 = v pořádku)

Návratové kódy: 0 = hotovo, 1 = aplikaci nejde spustit, 3 = běží stahování, chybí přepis řeči.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import sysconfig
import time
from pathlib import Path

SLOZKA = Path(__file__).resolve().parent
ZNACKA = Path(sys.prefix) / "whisper-stahovac.json"
VERZE_INSTALACE = 1
ZAZNAM = SLOZKA / "instalace.log"
WINDOWS = sys.platform == "win32"
VYCHOZI_MODEL = "small"
VELIKOST_MODELU = 483_617_219

TORCH_INDEX = "https://download.pytorch.org/whl/"
# Vyzkoušené verze pro jednotlivá sestavení; když zmizí, vezme se nejnovější
TORCH_VERZE = {"cpu": "2.16.0", "cu126": "2.14.1", "cu128": "2.11.0"}
VC_REDIST = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
ZAKLADNI_MODULY = ("PyQt6", "yt_dlp", "yt_dlp_ejs", "imageio_ffmpeg", "deno", "certifi", "tqdm")
WHISPER_MODULY = ("torch", "whisper")

_zaznam = None


# ---------------------------------------------------------------- výpis a záznam

def _otevri_zaznam() -> None:
    global _zaznam
    try:
        _zaznam = open(ZAZNAM, "w", encoding="utf-8", errors="replace")
    except OSError:
        _zaznam = None


def do_zaznamu(text: str) -> None:
    if _zaznam:
        _zaznam.write(text + "\n")
        _zaznam.flush()


def rekni(text: str = "") -> None:
    print(text, flush=True)
    do_zaznamu(text)


def _prostredi() -> dict:
    env = dict(os.environ)
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    return env


# ---------------------------------------------------------------- pip

def _megabajty(b: float) -> str:
    return f"{b / 1e6:.0f} MB"


def pip(*argumenty: str) -> bool:
    """Spustí pip, do okna píše srozumitelný průběh a vše podrobně ukládá do záznamu."""
    prikaz = [sys.executable, "-m", "pip", *argumenty]
    if argumenty and argumenty[0] == "install":
        prikaz += ["--progress-bar", "raw", "--retries", "8", "--timeout", "60", "--no-input"]
    do_zaznamu("$ " + " ".join(prikaz))
    try:
        proces = subprocess.Popen(
            prikaz, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=_prostredi(),
            cwd=str(SLOZKA), encoding="utf-8", errors="replace",
        )
    except OSError as chyba:
        rekni(f"   Nejde spustit pip: {chyba}")
        return False
    posledni = 0.0
    otevreny_radek = False
    for radek in proces.stdout:
        radek = radek.rstrip()
        prubeh = re.match(r"Progress (\d+) of (\d+)", radek)
        if prubeh:
            hotovo, celkem = int(prubeh.group(1)), int(prubeh.group(2))
            if celkem > 5_000_000 and (time.time() - posledni > 0.5 or hotovo >= celkem):
                posledni = time.time()
                otevreny_radek = True
                print(f"\r      {hotovo * 100 // celkem:3d} %  ({_megabajty(hotovo)} z {_megabajty(celkem)})   ",
                      end="", flush=True)
            continue
        do_zaznamu("  " + radek)
        if otevreny_radek:
            print(flush=True)
            otevreny_radek = False
        stahuji = re.match(r"\s*Downloading (?:https?://\S+/)?([A-Za-z0-9_.]+?)-\d\S* \(([\d.]+) ([kMG]B)\)", radek)
        if stahuji and (stahuji.group(3) == "GB" or (stahuji.group(3) == "MB" and float(stahuji.group(2)) > 5)):
            print(f"   Stahuji {stahuji.group(1)} ({stahuji.group(2)} {stahuji.group(3)})", flush=True)
        elif radek.startswith("Installing collected packages"):
            print("   Rozbaluji na disk, chvíli to trvá...", flush=True)
        elif radek.startswith("ERROR"):
            print("   " + radek[:300], flush=True)
    return proces.wait() == 0


def nainstaluj(*balicky: str, index: str = "", pokusu: int = 3, jen_overene: bool = True) -> bool:
    """Nejdřív zkusí verze, se kterými je aplikace vyzkoušená, potom nejnovější dostupné."""
    zaklad = ["install", "--upgrade-strategy", "only-if-needed"]
    if index:
        zaklad += ["--index-url", index]
    overene = SLOZKA / "overene-verze.txt"
    for pokus in range(1, pokusu + 1):
        s_verzemi = ["-c", str(overene)] if jen_overene and overene.is_file() and pokus < pokusu else []
        if pip(*zaklad, *s_verzemi, *balicky):
            return True
        if pokus < pokusu:
            rekni(f"   Nepovedlo se, zkouším znovu ({pokus + 1}. pokus z {pokusu})...")
            time.sleep(3 * pokus)
    return False


# ---------------------------------------------------------------- zkoušky

def zkus(kod: str, limit: int = 180) -> tuple:
    """Spustí kousek Pythonu zvlášť, aby pád knihovny neshodil instalaci. Vrací (povedlo se, výpis)."""
    try:
        r = subprocess.run(
            [sys.executable, "-c", kod], capture_output=True, encoding="utf-8", errors="replace",
            timeout=limit, env=_prostredi(), cwd=str(SLOZKA),
        )
    except (OSError, subprocess.TimeoutExpired) as chyba:
        do_zaznamu(f"  zkouška neproběhla: {chyba}")
        return False, str(chyba)
    vypis = (r.stdout + r.stderr).strip()
    do_zaznamu(f"  zkouška, kód {r.returncode}: {vypis[-3000:]}")
    return r.returncode == 0, vypis


ZKOUSKY_ZAKLADU = (
    ("okno aplikace (PyQt6)", "from PyQt6 import QtCore, QtGui, QtWidgets, QtNetwork"),
    ("stahování (yt-dlp)", "import yt_dlp, yt_dlp_ejs"),
    ("převod zvuku (ffmpeg)",
     "import sys; sys.path.insert(0, '.')\n"
     "from whisper_stahovac.paths import get_ffmpeg_exe\n"
     "import subprocess; subprocess.run([get_ffmpeg_exe(), '-version'], check=True, stdout=subprocess.DEVNULL)"),
    ("pomocník pro YouTube (deno)",
     "import sys; sys.path.insert(0, '.')\n"
     "from whisper_stahovac.paths import get_js_runtimes\n"
     "import subprocess; subprocess.run([get_js_runtimes()['deno']['path'], '--version'], check=True, "
     "stdout=subprocess.DEVNULL)"),
)
STARSI_QT = ("PyQt6==6.9.1", "PyQt6-Qt6==6.9.2")
NEZBYTNE = 2  # první dvě zkoušky: bez nich aplikaci nemá smysl spouštět


def zkus_zaklad() -> tuple:
    chybi, zavazne = [], False
    for poradi, (nazev, kod) in enumerate(ZKOUSKY_ZAKLADU):
        ok, _ = zkus(kod)
        rekni(f"   {'OK    ' if ok else 'CHYBA '} {nazev}")
        if not ok:
            chybi.append(nazev)
            zavazne = zavazne or poradi < NEZBYTNE
    return chybi, zavazne


def zkus_torch(cuda: bool) -> bool:
    kod = "import torch\nx = torch.ones(1, 1, 64)\n"
    if cuda:
        kod += "assert torch.cuda.is_available(), 'grafika není dostupná'\nx = x.cuda()\n"
    kod += "torch.nn.Conv1d(1, 4, 3).to(x.device)(x).sum().item()"
    return zkus(kod)[0]


# ---------------------------------------------------------------- systém

def volne_gb() -> float:
    try:
        return shutil.disk_usage(SLOZKA).free / 1e9
    except OSError:
        return 999.0


def je_internet() -> bool:
    for adresa in ("pypi.org", "files.pythonhosted.org", "download.pytorch.org"):
        try:
            with socket.create_connection((adresa, 443), timeout=6):
                return True
        except OSError:
            continue
    # Firemní síť může pouštět ven jen přes proxy; o té rozhodne až pip.
    return bool(os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"))


def dlouhe_cesty_povolene() -> bool:
    try:
        import winreg  # type: ignore
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as klic:
            return winreg.QueryValueEx(klic, "LongPathsEnabled")[0] == 1
    except Exception:
        return False


def zkontroluj_misto() -> str:
    """Vrátí srozumitelný důvod, proč v téhle složce nejde instalovat, nebo prázdný text."""
    if sys.version_info < (3, 11):
        return f"Je potřeba Python 3.11 nebo novější, tenhle je {platform.python_version()}."
    if sys.maxsize <= 2 ** 32:
        return "Tohle je 32bitový Python. Knihovny jsou jen pro 64bitový systém."
    try:
        zkouska = SLOZKA / ".zkouska-zapisu"
        zkouska.write_text("ok", encoding="utf-8")
        zkouska.unlink()
    except OSError:
        return (f"Do složky {SLOZKA} nejde zapisovat.\n"
                "Přesuň celou složku aplikace jinam, třeba na Plochu nebo do Dokumentů.")
    if WINDOWS and not dlouhe_cesty_povolene():
        # Nejdelší soubor v knihovnách má kolem 150 znaků, Windows dovolí dohromady 259.
        nejvic = 259 - 150 - len(r"\python-win\Lib\site-packages" + "\\")
        if len(str(SLOZKA)) > nejvic:
            return (f"Složka aplikace je moc hluboko (cesta má {len(str(SLOZKA))} znaků, Windows zvládnou {nejvic}).\n"
                    r"Přesuň ji blíž, třeba do C:\Whisper-Stahovac, a spusť Spustit.bat znovu.")
    return ""


_zamek = None


def zamkni() -> bool:
    """Nedočkavé druhé dvojkliknutí nesmí pustit dvě instalace přes sebe. Zámek zmizí sám s procesem."""
    global _zamek
    try:
        _zamek = open(Path(sys.prefix) / "instalace.zamek", "a+")
    except OSError:
        return True
    try:
        if WINDOWS:
            import msvcrt
            _zamek.seek(0)
            msvcrt.locking(_zamek.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(_zamek, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def grafika() -> dict:
    """Zjistí kartu NVIDIA přes nvidia-smi. Prázdný slovník = žádná použitelná."""
    program = shutil.which("nvidia-smi")
    if not program and WINDOWS:
        stary = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "NVIDIA Corporation" / "NVSMI" / "nvidia-smi.exe"
        program = str(stary) if stary.is_file() else None
    if not program:
        return {}
    for dotaz in ("name,driver_version,compute_cap", "name,driver_version"):
        try:
            r = subprocess.run([program, f"--query-gpu={dotaz}", "--format=csv,noheader"],
                               capture_output=True, encoding="utf-8", errors="replace", timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return {}
        radky = [x for x in r.stdout.splitlines() if "," in x]
        if r.returncode == 0 and radky:
            casti = [c.strip() for c in radky[0].split(",")]
            return {"nazev": casti[0], "ovladac": _cislo(casti[1]), "generace": _cislo(casti[2]) if len(casti) > 2 else 0.0}
    return {}


def _cislo(text: str) -> float:
    m = re.match(r"\d+(\.\d+)?", text)
    return float(m.group(0)) if m else 0.0


def varianty_torch(karta: dict) -> list:
    """Které sestavení PyTorche zkusit, v pořadí. Poslední je vždycky procesor."""
    procesor = ("cpu", "procesor")
    if not karta:
        return [procesor]
    if karta["generace"] and karta["generace"] < 5:
        rekni(f"   Karta {karta['nazev']} je na přepis moc stará, použiju procesor.")
        return [procesor]
    if karta["ovladac"] and karta["ovladac"] < 528:
        rekni(f"   Ovladač karty {karta['nazev']} je starý ({karta['ovladac']:.0f}), použiju procesor.")
        rekni("   Po aktualizaci ovladače NVIDIA spusť instalaci znovu a přepis bude mnohem rychlejší.")
        return [procesor]
    if karta["generace"] >= 10:  # řada RTX 50 a novější
        return [("cu128", karta["nazev"]), procesor]
    return [("cu126", karta["nazev"]), procesor]


def chybejici_knihovny_qt() -> tuple:
    """Na Linuxu Qt potřebuje pár systémových knihoven, které pip dodat neumí.
    Vrací (všechny chybějící, jen ty, bez kterých se neotevře okno)."""
    spec = importlib.util.find_spec("PyQt6")
    ldd = shutil.which("ldd")
    if WINDOWS or not spec or not spec.origin or not ldd:
        return [], []
    qt = Path(spec.origin).parent / "Qt6"
    pro_okno = ["lib/libQt6Widgets.so.6", "lib/libQt6Network.so.6"]
    if not os.environ.get("WAYLAND_DISPLAY"):
        pro_okno.append("plugins/platforms/libqxcb.so")
    chybi = {}
    for soubor in pro_okno + ["lib/libQt6Multimedia.so.6", "plugins/multimedia/libffmpegmediaplugin.so"]:
        if (qt / soubor).is_file():
            r = subprocess.run([ldd, str(qt / soubor)], capture_output=True, text=True)
            for knihovna in re.findall(r"(\S+) => not found", r.stdout):
                chybi[knihovna] = chybi.get(knihovna, False) or soubor in pro_okno
    return sorted(chybi), sorted(k for k, okno in chybi.items() if okno)


SYSTEMOVE_BALICKY = {
    "apt-get": ("apt-get install -y -qq", "libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 "
                "libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxkbcommon-x11-0 libegl1 libgl1 "
                "libdbus-1-3 libfontconfig1 libglib2.0-0 libpulse0 libgssapi-krb5-2 libva2 libva-drm2 libva-x11-2 libxrandr2"),
    "dnf": ("dnf install -y", "xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil "
            "libxkbcommon-x11 mesa-libEGL mesa-libGL dbus-libs fontconfig pulseaudio-libs krb5-libs libva libXrandr"),
    "zypper": ("zypper --non-interactive install", "libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 "
               "libxcb-render-util0 libxkbcommon-x11-0 Mesa-libEGL1 Mesa-libGL1 libpulse0 krb5 libva2 libva-drm2 libva-x11-2 libXrandr2 libfontconfig1 "
               "libgthread-2_0-0 libxcb-shape0"),
    "pacman": ("pacman -S --needed --noconfirm", "xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms "
               "xcb-util-renderutil libxkbcommon-x11 libglvnd fontconfig libpulse krb5 libva libxrandr"),
}


def doplnit_systemove_knihovny() -> bool:
    """Vrací False, jen když by se kvůli chybějícím knihovnám neotevřelo okno."""
    chybi, _ = chybejici_knihovny_qt()
    if not chybi:
        return True
    rekni("   V systému chybí knihovny: " + ", ".join(chybi[:6]) + (" ..." if len(chybi) > 6 else ""))
    for spravce, (prikaz, balicky) in SYSTEMOVE_BALICKY.items():
        if not shutil.which(spravce):
            continue
        root = os.geteuid() == 0  # type: ignore[attr-defined]
        if not root and (not shutil.which("sudo") or not sys.stdin.isatty()):
            rekni(f"   Doplníš je v terminálu příkazem:\n      sudo {prikaz} {balicky}")
            break
        rekni("   Doplním je teď" + ("." if root else ", systém se zeptá na tvoje heslo."))
        predpona = [] if root else ["sudo"]
        if spravce == "apt-get":
            subprocess.call([*predpona, "apt-get", "update", "-qq"])
        if subprocess.call([*predpona, *prikaz.split(), *balicky.split()]) != 0:
            # Stačí jeden přejmenovaný balíček a správce odmítne celý seznam; zkus je po jednom
            for balicek in balicky.split():
                subprocess.call([*predpona, *prikaz.split(), balicek],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if spravce in ("dnf", "zypper"):
            # Názvy balíčků se liší, ale tyhle systémy umí najít balíček podle chybějícího souboru.
            # Víc kol: nově doplněná knihovna může potřebovat další.
            for _ in range(3):
                chybi, _okno = chybejici_knihovny_qt()
                for knihovna in chybi:
                    subprocess.call([*predpona, *prikaz.split(), f"{knihovna}()(64bit)"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if not chybi:
                    break
        break
    else:
        rekni("   Doplň je prosím správcem balíčků svého systému.")
    chybi, pro_okno = chybejici_knihovny_qt()
    if chybi:
        rekni("   Pořád chybí: " + ", ".join(chybi))
    return not pro_okno


# ---------------------------------------------------------------- značka o hotové instalaci

def nacti_znacku() -> dict:
    try:
        data = json.loads(ZNACKA.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def uloz_znacku(**hodnoty) -> None:
    hodnoty.update(verze=VERZE_INSTALACE, python=platform.python_version(), slozka=str(SLOZKA))
    try:
        ZNACKA.write_text(json.dumps(hodnoty, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as chyba:
        do_zaznamu(f"  značku nejde uložit: {chyba}")


def zkontroluj() -> int:
    """Rychlá kontrola při každém spuštění: nic nestahuje a nesahá na internet."""
    znacka = nacti_znacku()
    if znacka.get("verze") != VERZE_INSTALACE:
        return 1
    if any(importlib.util.find_spec(m) is None for m in ZAKLADNI_MODULY):
        return 1
    if znacka.get("whisper") == "vynechan":
        return 0
    if znacka.get("whisper") != "ok" or any(importlib.util.find_spec(m) is None for m in WHISPER_MODULY):
        return 3
    return 0


# ---------------------------------------------------------------- vlastní instalace

def doinstaluj_visual_c() -> bool:
    """Poslední možnost na Windows: oficiální knihovny Visual C++ přímo do systému. Běžně nejsou potřeba,
    aplikace má vlastní (msvc-runtime), ale na poškozených nebo hodně starých Windows pomůžou."""
    if not WINDOWS:
        return False
    rekni("   Zkouším ještě knihovny Visual C++ od Microsoftu. Windows se zeptají na povolení, klikni na Ano.")
    soubor = SLOZKA / "vc_redist.x64.exe"
    kod = ("import urllib.request, sys; sys.path.insert(0, '.')\n"
           "from whisper_stahovac.paths import zajisti_certifikaty\nzajisti_certifikaty()\n"
           f"urllib.request.urlretrieve({VC_REDIST!r}, {str(soubor)!r})")
    try:
        if not zkus(kod)[0]:
            return False
        # Start-Process -Verb RunAs zobrazí dotaz Windows na povolení správce
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "$p = Start-Process -FilePath $env:WS_VC -ArgumentList '/install','/passive','/norestart' "
             "-Verb RunAs -Wait -PassThru; exit $p.ExitCode"],
            env={**_prostredi(), "WS_VC": str(soubor)}, timeout=900)
        do_zaznamu(f"  vc_redist, kód {r.returncode}")
        return r.returncode in (0, 1638, 3010)  # 1638 = novější už je, 3010 = hotovo, chce restart
    except (OSError, subprocess.TimeoutExpired) as chyba:
        do_zaznamu(f"  vc_redist: {chyba}")
        return False
    finally:
        soubor.unlink(missing_ok=True)


def instaluj_whisper() -> bool:
    karta = grafika()
    if karta:
        rekni(f"   Grafická karta: {karta['nazev']} (přepis poběží na ní, bude rychlý)")
    else:
        rekni("   Karta NVIDIA tu není, přepis poběží na procesoru (pomalejší, ale funguje).")

    for index, kde in varianty_torch(karta):
        cuda = index != "cpu"
        potreba = 9 if cuda else 3
        if importlib.util.find_spec("torch") and zkus_torch(cuda):
            rekni(f"   PyTorch už tu je a funguje ({kde}).")
            break
        if volne_gb() < potreba:
            rekni(f"   Na disku je volno jen {volne_gb():.1f} GB, tahle varianta potřebuje {potreba} GB.")
            continue
        if importlib.util.find_spec("torch"):
            pip("uninstall", "-y", "torch")
        rekni(f"   Stahuji PyTorch ({'asi 2,5 GB' if cuda else 'asi 200 MB'})...")
        zdroj = TORCH_INDEX + index
        stazeno = (nainstaluj(f"torch=={TORCH_VERZE[index]}", index=zdroj, pokusu=2)
                   or nainstaluj("torch", index=zdroj, jen_overene=False))
        if stazeno and (zkus_torch(cuda) or (not cuda and doinstaluj_visual_c() and zkus_torch(cuda))):
            rekni(f"   OK     PyTorch běží: {kde}")
            break
        rekni(f"   PyTorch pro {kde} tady nefunguje." + (" Zkusím procesor." if cuda else ""))
    else:
        return False

    rekni("   Instaluji Whisper...")
    if not nainstaluj("-r", str(SLOZKA / "requirements-whisper.txt")):
        return False
    return zkus("import whisper")[0]


ZKOUSKA_MODELU = """
import sys, numpy
sys.path.insert(0, '.')
from whisper_stahovac.paths import get_whisper_download_root, init_runtime_environment
init_runtime_environment()
import torch, whisper
from whisper_stahovac.modely import stahni_model
stahni_model(MODEL, get_whisper_download_root(MODEL))
kde = 'cuda' if torch.cuda.is_available() else 'cpu'
def nacti(kde):
    m = whisper.load_model(MODEL, device=kde, download_root=get_whisper_download_root(MODEL))
    m.transcribe(numpy.zeros(32000, dtype=numpy.float32), language='cs', fp16=kde == 'cuda')
try:
    nacti(kde)
except Exception:
    if kde == 'cpu':
        raise
    nacti('cpu')
"""


def stahni_a_vyzkousej_model() -> bool:
    """Stáhne výchozí model a zkusí s ním přepis. Ukazuje procenta, aby okno nevypadalo zaseknuté."""
    soubor = SLOZKA / "models" / "whisper" / f"{VYCHOZI_MODEL}.pt"
    cast = soubor.with_name(soubor.name + ".part")  # nedotažený, viz whisper_stahovac/modely.py
    vystup = Path(sys.prefix) / "zkouska-modelu.log"
    hotove_od_zacatku = soubor.is_file() and soubor.stat().st_size >= VELIKOST_MODELU
    try:
        with open(vystup, "w", encoding="utf-8") as cil:
            proces = subprocess.Popen(
                [sys.executable, "-c", ZKOUSKA_MODELU.replace("MODEL", repr(VYCHOZI_MODEL))],
                stdout=cil, stderr=subprocess.STDOUT, env=_prostredi(), cwd=str(SLOZKA))
            ukazano, minule = False, -1
            while proces.poll() is None:
                time.sleep(0.5)
                velikost = next((s.stat().st_size for s in (soubor, cast) if s.is_file()), 0)
                if hotove_od_zacatku or velikost in (0, minule):
                    continue
                minule, ukazano = velikost, True
                print(f"\r      {min(100, velikost * 100 // VELIKOST_MODELU):3d} %  "
                      f"({_megabajty(velikost)} z {_megabajty(VELIKOST_MODELU)})   ", end="", flush=True)
                if velikost >= VELIKOST_MODELU:
                    print("\n   Staženo, zkouším přepis...", flush=True)
                    hotove_od_zacatku, ukazano = True, False
            if ukazano:
                print(flush=True)
        do_zaznamu(f"  zkouška modelu, kód {proces.returncode}: "
                   + vystup.read_text(encoding="utf-8", errors="replace").replace("\r", "\n")[-1500:])
        return proces.returncode == 0
    except OSError as chyba:
        do_zaznamu(f"  zkouška modelu: {chyba}")
        return False


def hlavni(bez_whisper: bool) -> int:
    if not zamkni():
        print("Příprava už běží v jiném okně. Počkej, až skončí, a tohle okno zavři.", flush=True)
        return 1
    _otevri_zaznam()
    do_zaznamu(f"{time.strftime('%Y-%m-%d %H:%M')} {platform.platform()} Python {platform.python_version()} {SLOZKA}")
    duvod = zkontroluj_misto()
    if duvod:
        rekni("CHYBA: " + duvod)
        return 1
    if not je_internet():
        rekni("CHYBA: Počítač teď není připojený k internetu (nebo ho blokuje firewall).")
        rekni("Připoj ho a spusť aplikaci znovu, instalace naváže tam, kde skončila.")
        return 1

    rekni("[1/4] Připravuji instalátor knihoven")
    if importlib.util.find_spec("pip") is None:
        subprocess.call([sys.executable, "-m", "ensurepip", "--upgrade", "--default-pip"], env=_prostredi())
    pip("install", "--upgrade", "pip")

    rekni("[2/4] Stahuji okno aplikace, yt-dlp a ffmpeg (asi 250 MB)")
    if volne_gb() < 1.5:
        rekni(f"CHYBA: Na disku je volno jen {volne_gb():.1f} GB, i samotný stahovač potřebuje aspoň 1,5 GB.")
        return 1
    if not nainstaluj("-r", str(SLOZKA / "requirements.txt")):
        rekni("CHYBA: Základní knihovny se nepodařilo stáhnout. Podrobnosti jsou v souboru instalace.log.")
        return 1
    knihovny_ok = doplnit_systemove_knihovny()
    if WINDOWS and not zkus(ZKOUSKY_ZAKLADU[0][1])[0]:
        # Nové Qt potřebuje součásti, které starší sestavení Windows 10 nemají
        rekni("   Nejnovější okno tady nefunguje, zkouším starší verzi...")
        nainstaluj(*STARSI_QT, jen_overene=False)
    chybi, zavazne = zkus_zaklad()
    if zavazne or not knihovny_ok:
        rekni("CHYBA: Okno aplikace tady zatím nepůjde spustit. Podrobnosti jsou v souboru instalace.log.")
        return 1

    if bez_whisper:
        uloz_znacku(whisper="vynechan", chybi=chybi)
        rekni("[3/4] Přepis řeči vynechávám (--bez-whisper)")
        rekni("[4/4] Hotovo")
        return 0

    rekni("[3/4] Stahuji přepis řeči (Whisper)")
    uloz_znacku(whisper="chybi", chybi=chybi)
    if not instaluj_whisper():
        rekni("")
        rekni("POZOR: Stahování videí funguje, ale přepis řeči se nainstalovat nepodařilo.")
        rekni("Při příštím spuštění to aplikace zkusí znovu. Podrobnosti jsou v souboru instalace.log.")
        return 3

    rekni(f"[4/4] Stahuji model pro přepis '{VYCHOZI_MODEL}' (asi 480 MB) a zkouším ho")
    model_ok = stahni_a_vyzkousej_model()
    rekni("   OK     přepis řeči vyzkoušen" if model_ok else
          "   Model se teď nestáhl nebo nerozběhl. Aplikace ho zkusí stáhnout při prvním přepisu.")
    uloz_znacku(whisper="ok", model=model_ok, chybi=chybi)
    rekni("")
    rekni("Hotovo, všechno je připravené.")
    return 0


def main() -> int:
    for proud in (sys.stdout, sys.stderr):
        try:
            proud.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:
            pass
    p = argparse.ArgumentParser(description="Instalace Whisper Stahovače")
    p.add_argument("--zkontroluj", action="store_true", help="jen rychlá kontrola, nic nestahuje")
    p.add_argument("--bez-whisper", "--no-whisper", action="store_true", help="bez přepisu řeči")
    args = p.parse_args()
    if args.zkontroluj:
        return zkontroluj()
    try:
        return hlavni(args.bez_whisper)
    except KeyboardInterrupt:
        rekni("\nPřerušeno. Příště instalace naváže tam, kde skončila.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
