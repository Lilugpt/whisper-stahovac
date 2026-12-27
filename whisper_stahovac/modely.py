# -*- coding: utf-8 -*-
"""Stažení modelu Whisper, které přežije výpadek internetu.

Whisper umí model stáhnout sám, ale jen jedním tahem: když spojení spadne, skončí chybou a příště
začíná od nuly (480 MB až 3 GB). Tady se nedotažený soubor nechá stranou jako .part a naváže se na něj.
"""

import errno
import hashlib
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Optional

POKUSU = 8
BLOK = 256 * 1024


class StahovaniZastaveno(Exception):
    """Uživatel dal stop. Nedotažený soubor zůstává a příště se na něj naváže."""


def _otisk(soubor: Path) -> str:
    h = hashlib.sha256()
    with open(soubor, "rb") as f:
        for blok in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(blok)
    return h.hexdigest()


def stahni_soubor(adresa: str, cil: Path, otisk: str,
                  prubeh: Optional[Callable[[int, int], None]] = None,
                  zastav: Optional[Callable[[], bool]] = None,
                  cekani: float = 2.0) -> None:
    """Stáhne soubor do cíle. Cíl vznikne až po ověření otisku, takže nikdy nezůstane poškozený."""
    cast = cil.with_name(cil.name + ".part")
    cil.parent.mkdir(parents=True, exist_ok=True)
    if cil.is_file():
        if _otisk(cil) == otisk:
            return
        os.replace(cil, cast)  # nejspíš nedotažený z dřívějška, zkusíme navázat

    pokus, posledni, nejdal = 0, None, 0
    while pokus < POKUSU:
        if zastav and zastav():
            raise StahovaniZastaveno()
        mam = cast.stat().st_size if cast.is_file() else 0
        nejdal = max(nejdal, mam)
        try:
            zadost = urllib.request.Request(adresa, headers={"Range": f"bytes={mam}-"} if mam else {})
            with urllib.request.urlopen(zadost, timeout=30) as zdroj:
                if mam and zdroj.status != 206:
                    mam = 0  # server navázat neumí
                celkem = mam + int(zdroj.headers.get("Content-Length") or 0)
                with open(cast, "ab" if mam else "wb") as f:
                    while True:
                        blok = zdroj.read(BLOK)
                        if not blok:
                            break
                        f.write(blok)
                        mam += len(blok)
                        if prubeh:
                            prubeh(mam, celkem)
                        if zastav and zastav():
                            raise StahovaniZastaveno()
            if mam < celkem:
                raise ConnectionError(f"spojení skončilo na {mam} z {celkem} B")
        except urllib.error.HTTPError as e:
            if e.code != 416:  # 416 = není co dotahovat, soubor je celý
                posledni = e
                pokus += 1
                time.sleep(min(cekani * pokus, 20))
                continue
        except OSError as e:
            if e.errno == errno.ENOSPC:
                raise RuntimeError("na disku došlo místo, uvolni ho a zkus to znovu") from e
            posledni = e
            # Dokud stahování postupuje, pokusy neubývají; vzdá se až když se nehne vůbec
            pokus = 1 if mam > nejdal else pokus + 1
            time.sleep(min(cekani * pokus, 20))
            continue
        if _otisk(cast) == otisk:
            os.replace(cast, cil)
            return
        cast.unlink(missing_ok=True)
        posledni = RuntimeError("stažený soubor je poškozený")
        pokus += 1
    raise RuntimeError(f"model se nepodařilo stáhnout, zkontroluj internet a zkus to znovu ({posledni})")


def stahni_model(nazev: str, koren: Optional[str] = None,
                 prubeh: Optional[Callable[[int, int], None]] = None,
                 zastav: Optional[Callable[[], bool]] = None) -> None:
    """Zajistí, že model je na disku celý. Neznámý název nechá na Whisperu."""
    import whisper  # type: ignore

    adresa = getattr(whisper, "_MODELS", {}).get(nazev)
    if not adresa:
        return
    slozka = Path(koren) if koren else Path(
        os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache") / "whisper"
    stahni_soubor(adresa, slozka / adresa.rsplit("/", 1)[-1], adresa.split("/")[-2], prubeh, zastav)
