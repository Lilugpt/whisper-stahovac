# -*- coding: utf-8 -*-
"""
Jádro stahovače a přepisovače:
- InfoFetchThread (načtení metadat a nejbohatšího seznamu kvalit s preferencí funkčního YT klienta)
- TranscribeWorker (stahování s rotací YT klientů, volitelné cookies z prohlížeče s fallbackem,
  live-detekce, profily/playlisty, němá videa bez zbytečného 2. stahování,
  ffmpeg konverze do MP3 s živým progress barem, lazy Whisper GPU/CPU přepis i celých playlistů)
- Programatické API: download_media(), transcribe_media()
"""

from __future__ import annotations

import gc
import json
import os
import re
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import QThread, pyqtSignal

from .modely import StahovaniZastaveno, stahni_model
from .paths import (
    MEDIA_EXTS,
    PLAYER_VIDEO_EXTS,
    SUBPROCESS_FLAGS,
    YT_CLIENTS,
    check_curl_cffi,
    default_output_dir,
    format_duration,
    get_ffmpeg_exe,
    get_js_runtimes,
    get_ordered_yt_clients,
    get_whisper_download_root,
    get_yt_dlp_cmd,
    load_config,
)

_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

COOKIES_BROWSERS = ("Žádné", "Chrome", "Firefox", "Edge", "Brave", "Chromium")
_COOKIES_BROWSER_MAP = {
    "chrome": "chrome",
    "firefox": "firefox",
    "edge": "edge",
    "brave": "brave",
    "chromium": "chromium",
}
_COOKIE_ERROR_HINTS = (
    "cookie", "dpapi", "keyring", "secretstorage", "sqlite",
    "could not find", "cannot find", "failed to decrypt", "permission denied",
)

_PREFERRED_YT_CLIENT = ""


def set_preferred_yt_client(client: str) -> None:
    global _PREFERRED_YT_CLIENT
    c = (client or "").strip()
    if not c or c in YT_CLIENTS:
        _PREFERRED_YT_CLIENT = c


def get_preferred_yt_client() -> str:
    return _PREFERRED_YT_CLIENT


def browser_cookie_tuple(browser_label: str) -> Optional[Tuple[str]]:
    key = _COOKIES_BROWSER_MAP.get((browser_label or "").strip().lower())
    return (key,) if key else None


def _looks_like_cookie_error(err: Exception) -> bool:
    low = str(err).lower()
    return any(h in low for h in _COOKIE_ERROR_HINTS)


def is_collection_url_for(url: str) -> bool:
    """Pozná odkaz na celý playlist / kanál / profil (stahuje se jako kolekce).
    Odkazy typu youtube.com/@kanal/live nebo /live/<id> jsou JEDNO (živé) video, ne kolekce:
    musí projít kontrolou živého přenosu, jinak by se začal stahovat nekonečný stream."""
    u = (url or "").lower()
    if re.search(r"/live(?:[/?#]|$)", u):
        return False
    return (
        "/users/" in u
        or "/channel/" in u
        or "/playlist" in u
        or "/channels/" in u
        or "/profiles/" in u
        or "/@" in u
        or ("list=" in u and "watch?v=" not in u)
    )


def _remove_dir_if_empty(folder) -> bool:
    """Smaže složku jen tehdy, když je úplně prázdná. Vrací True, pokud byla smazána."""
    try:
        p = Path(folder)
        if p.is_dir() and not any(p.iterdir()):
            p.rmdir()
            return True
    except OSError:
        pass
    return False


def load_audio_hidden(path: str):
    """Načte zvuk pro Whisper stejně jako whisper.load_audio, ale na Windows bez problikávajícího
    černého okna (aplikace tam běží přes pythonw.exe) a vždy s ffmpeg, který si aplikace našla."""
    import numpy as np  # type: ignore

    cmd = [
        get_ffmpeg_exe() or "ffmpeg", "-nostdin", "-threads", "0", "-i", str(path),
        "-f", "s16le", "-ac", "1", "-acodec", "pcm_s16le", "-ar", "16000", "-",
    ]
    r = subprocess.run(cmd, capture_output=True, **SUBPROCESS_FLAGS)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", errors="replace")[-2000:] or "ffmpeg nenačetl zvuk")
    return np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768.0


def _friendly_transcribe_error(source: str, err: Exception) -> str:
    """Z dlouhého výpisu ffmpeg / Whisperu udělá krátkou srozumitelnou hlášku."""
    name = Path(str(source)).name
    low = str(err).lower()
    if "does not contain any stream" in low or "output file does not contain" in low:
        return f"❌ {name}: soubor nemá zvukovou stopu (němé video) — není co přepsat."
    if "no such file" in low or "does not exist" in low:
        return f"❌ {name}: soubor nebyl nalezen."
    first = next((ln.strip() for ln in str(err).splitlines() if ln.strip()), str(err))
    return f"❌ Chyba přepisu ({name}): {first[:200]}"


class InfoFetchThread(QThread):
    info_ready = pyqtSignal(dict)
    info_error = pyqtSignal(str)
    yt_client_succeeded = pyqtSignal(str)

    def __init__(self, url: str, cookies_browser: str = "Žádné"):
        super().__init__()
        self.url = url
        self.cookies_browser = cookies_browser
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            import yt_dlp as _ydl  # type: ignore
        except ImportError:
            if not self._cancelled:
                self.info_error.emit("yt-dlp není nainstalováno")
            return

        url_lower = self.url.lower()
        is_youtube = "youtube.com" in url_lower or "youtu.be" in url_lower
        ffmpeg_path = get_ffmpeg_exe()
        curl_ok, impersonate = check_curl_cffi()
        cookie_tuple = browser_cookie_tuple(self.cookies_browser)

        opts: Dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
            "noplaylist": True,
            "socket_timeout": 15,
            "js_runtimes": get_js_runtimes(),
        }
        if ffmpeg_path:
            opts["ffmpeg_location"] = ffmpeg_path
        if curl_ok and not is_youtube and impersonate is not None:
            opts["impersonate"] = impersonate
        if cookie_tuple:
            opts["cookiesfrombrowser"] = cookie_tuple

        clients = get_ordered_yt_clients(get_preferred_yt_client()) if is_youtube else (None,)

        def _n_video(info):
            return len([
                f for f in (info or {}).get("formats", [])
                if f.get("vcodec", "none") not in ("none", None, "") and f.get("height")
            ])

        best_info, best_n, best_client, last_err = None, -1, "", ""
        cookies_disabled_fallback = False

        for client in clients:
            if self._cancelled:
                return
            attempt = dict(opts)
            if cookies_disabled_fallback:
                attempt.pop("cookiesfrombrowser", None)
            if client:
                attempt["extractor_args"] = {"youtube": {"player_client": [client]}}
            try:
                with _ydl.YoutubeDL(attempt) as ydl:
                    info = ydl.extract_info(self.url, download=False)
                n = _n_video(info)
                if n > best_n:
                    best_info, best_n, best_client = info, n, (client or "")
                if n >= 5:
                    break
            except Exception as e:
                if "cookiesfrombrowser" in attempt and _looks_like_cookie_error(e):
                    cookies_disabled_fallback = True
                    attempt.pop("cookiesfrombrowser", None)
                    try:
                        with _ydl.YoutubeDL(attempt) as ydl:
                            info = ydl.extract_info(self.url, download=False)
                        n = _n_video(info)
                        if n > best_n:
                            best_info, best_n, best_client = info, n, (client or "")
                        if n >= 5:
                            break
                        continue
                    except Exception as e2:
                        last_err = str(e2)
                        continue
                last_err = str(e)
                continue

        if self._cancelled:
            return
        if best_info is not None:
            if best_client and best_n >= 5:
                set_preferred_yt_client(best_client)
                self.yt_client_succeeded.emit(best_client)
            self.info_ready.emit(best_info)
        else:
            self.info_error.emit(last_err or "nepodařilo se načíst info")


_WHISPER_MODEL_CACHE: Dict[str, Any] = {"key": None, "model": None}


class TranscribeStopped(Exception):
    """STOP tlačítko zachycené uvnitř Whisper smyčky."""


class TranscribeWorker(QThread):
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(int, float)
    progress_signal = pyqtSignal(float, str, str)
    media_signal = pyqtSignal(str, str)
    item_started_signal = pyqtSignal(str, int, int)
    item_finished_signal = pyqtSignal(str, bool)
    yt_client_succeeded = pyqtSignal(str)

    _YT_RADA = (
        "   💡 YouTube teď tohle video nepustil. Zkus to za pár minut znovu, "
        "nebo v nabídce Cookies vyber prohlížeč, ve kterém jsi na YouTube přihlášený."
    )
    _BOT_KEYWORDS = (
        "sign in to confirm", "confirm you", "not a bot", "cookies",
        "rate limit", "http error 429", "http error 403",
        "requested format is not available", "player response",
        "unable to extract", "failed to extract",
        "video is unavailable", "video unavailable",
    )

    def __init__(self, file_list, options, output_folder, url_formats=None):
        super().__init__()
        self._lock = threading.Lock()
        self.queue = list(file_list)
        self.file_list = file_list
        self.options = dict(options)
        self.output_folder = str(output_folder)
        self.url_formats = dict(url_formats or {})
        self.stop_flag = False
        self.whisper_model = None
        self.yt_folder_map: Dict[str, Path] = {}
        self.total_count = len(file_list)
        self._whisper_fp16 = False
        self._finished_emitted = False
        # Cesty skutečně uložených přepisů (TXT/SRT/VTT/JSON) — podle nich se pozná úspěch
        self.exported_files: List[str] = []

    def add_item(self, filepath: str, fmt: Optional[str] = None) -> bool:
        with self._lock:
            if filepath not in self.queue:
                self.queue.append(filepath)
                self.total_count += 1
                if fmt and filepath.startswith("YT:"):
                    self.url_formats[filepath[3:]] = fmt
                return True
            return False

    def remove_item(self, filepath: str) -> bool:
        with self._lock:
            if filepath in self.queue:
                self.queue.remove(filepath)
                return True
            return False

    def set_url_formats(self, formats: Dict[str, str]) -> None:
        with self._lock:
            self.url_formats.update(formats or {})

    def _get_url_format(self, url: str, default: Optional[str] = None) -> Optional[str]:
        with self._lock:
            return self.url_formats.get(url, default)

    def log(self, msg: str):
        self.log_signal.emit(msg)

    def stop(self):
        self.stop_flag = True

    def run(self):
        self._finished_emitted = False
        try:
            self._run_inner()
        except Exception as e:
            self.log(f"❌ Chyba zpracování: {str(e)[:300]}")
        finally:
            if not self._finished_emitted:
                self._finished_emitted = True
                self.finished_signal.emit(0, 0.0)

    def _pop_next(self) -> Optional[str]:
        with self._lock:
            if self.queue:
                return self.queue.pop(0)
        return None

    def _extract_temp_wav(self, video_path: str) -> Optional[str]:
        ffmpeg_exe = get_ffmpeg_exe()
        if not ffmpeg_exe:
            self.log("⚠️ ffmpeg není dostupný pro extrakci audia.")
            return None
        try:
            audio_extracted = str(Path(video_path).with_suffix(".wav"))
            cmd = [ffmpeg_exe, "-y", "-i", video_path, "-vn", "-ar", "16000", "-ac", "1", audio_extracted]
            subprocess.run(cmd, capture_output=True, timeout=600, **SUBPROCESS_FLAGS)
            if os.path.exists(audio_extracted):
                return audio_extracted
        except Exception as ex:
            self.log(f"⚠️ Extrakce selhala: {ex}")
        return None

    def _run_inner(self):
        model_size = self.options.get("model", "small")
        language = self.options.get("language", "Czech")
        with self._lock:
            total = len(self.queue)
        total_processed = 0
        total_duration = 0.0
        session_start = time.time()

        self.log("━" * 40)
        self.log(f"🚀 Whisper Stahovač: {total} položek ke zpracování")
        self.log(f"   Model: {model_size} | Jazyk: {language}")
        self.log("━" * 40)

        wants_transcribe = any(
            self.options.get(key, False)
            for key in ("export_txt", "export_srt", "export_vtt", "export_json")
        )
        if not wants_transcribe:
            while not self.stop_flag:
                filepath = self._pop_next()
                if filepath is None:
                    break

                total_processed += 1
                curr_idx = total_processed
                with self._lock:
                    total_in_queue = total_processed + len(self.queue)
                self.item_started_signal.emit(filepath, curr_idx, total_in_queue)

                started = time.time()
                item_success = False
                try:
                    if filepath.startswith("YT:"):
                        url = filepath[3:]
                        result = self.download_video_url(url, format_string=self._get_url_format(url))
                        if result.get("video_path") or result.get("audio_path"):
                            item_success = True
                    elif self.options.get("yt_download_audio") and os.path.isfile(filepath):
                        safe = re.sub(r'[\\/*?:"<>|]', "", Path(filepath).stem).strip()[:60].rstrip("._") or "audio"
                        folder = Path(self.output_folder) / safe
                        folder.mkdir(parents=True, exist_ok=True)
                        mp3 = self._mp3_from(
                            filepath,
                            folder,
                            from_video=Path(filepath).suffix.lower() in PLAYER_VIDEO_EXTS,
                        )
                        if mp3:
                            self.media_signal.emit(mp3, Path(filepath).stem)
                            item_success = True
                except Exception as e:
                    self.log(f"❌ Chyba stahování/konverze: {str(e)[:300]}")
                total_duration += time.time() - started
                self.item_finished_signal.emit(filepath, item_success)

            state = "ZASTAVENO" if self.stop_flag else "HOTOVO"
            self.log(f"✨ {state}: {total_processed} položek za {format_duration(time.time() - session_start)}")
            self._finished_emitted = True
            self.finished_signal.emit(total_processed, total_duration)
            return

        get_ffmpeg_exe()
        try:
            self.log("📦 Načítám Whisper knihovnu...")
            import whisper  # type: ignore
            import torch  # type: ignore

            if torch.cuda.is_available():
                device = "cuda"
                gpu_name = torch.cuda.get_device_name(0)
                self.log(f"🎮 GPU aktivní: {gpu_name}")
            else:
                device = "cpu"
                self.log("💻 Běžím na CPU")

            download_root = get_whisper_download_root(model_size)
            cache = _WHISPER_MODEL_CACHE
            key = (model_size, device, download_root)
            if cache["key"] == key and cache["model"] is not None:
                self.whisper_model = cache["model"]
                self.log(f"⚡ Model '{model_size}' načten z mezipaměti.")
            else:
                if cache["model"] is not None:
                    cache["model"] = None
                    gc.collect()
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                self.log(f"📥 Načítám Whisper model '{model_size}'...")
                load_kwargs: Dict[str, Any] = {"device": device}
                if download_root:
                    load_kwargs["download_root"] = download_root

                def _prubeh_modelu(mam: int, celkem: int):
                    if celkem:
                        self.progress_signal.emit(
                            mam * 100.0 / celkem, f"model {mam / 1e6:.0f} z {celkem / 1e6:.0f} MB", "")

                stahni_model(model_size, download_root, _prubeh_modelu, lambda: self.stop_flag)
                self.progress_signal.emit(0.0, "", "")
                try:
                    self.whisper_model = whisper.load_model(model_size, **load_kwargs)
                except Exception as le:
                    if device == "cuda":
                        self.log(f"⚠️ GPU CUDA nedostatek paměti ({str(le)[:80]}), přepínám na CPU...")
                        device = "cpu"
                        load_kwargs["device"] = "cpu"
                        self.whisper_model = whisper.load_model(model_size, **load_kwargs)
                    else:
                        raise
                cache["key"] = (model_size, device, download_root)
                cache["model"] = self.whisper_model
                self.log("✅ Model úspěšně načten!")
            self._whisper_fp16 = (device == "cuda")
        except ImportError:
            self.log("❌ Knihovna 'openai-whisper' nebo 'torch' není nainstalována.")
            self.log("   💡 Zavři aplikaci a spusť ji znovu přes Spustit, chybějící části se doinstalují samy.")
            self.log("   Nebo odškrtni TXT/SRT/VTT/JSON a jen stahuj.")
            return
        except StahovaniZastaveno:
            self.progress_signal.emit(0.0, "", "")
            self.log("⏹ Stahování modelu zastaveno. Příště naváže tam, kde skončilo.")
            return
        except Exception as e:
            self.progress_signal.emit(0.0, "", "")
            self.log(f"❌ Chyba načtení Whisperu: {e}")
            return

        succeeded = 0
        while not self.stop_flag:
            filepath = self._pop_next()
            if filepath is None:
                break

            total_processed += 1
            curr_idx = total_processed
            with self._lock:
                total_in_queue = total_processed + len(self.queue)
            self.item_started_signal.emit(filepath, curr_idx, total_in_queue)

            # Seznam (cesta_k_audiu, smazat_po_prepisu) — u playlistu obsahuje VŠECHNY soubory
            audio_targets: List[Tuple[str, bool]] = []
            force_audio_delete = False
            item_success = False

            if filepath.startswith("YT:"):
                url = filepath[3:]
                orig_vid = self.options.get("yt_download_video", True)
                orig_aud = self.options.get("yt_download_audio", True)
                if not orig_vid and not orig_aud:
                    self.log("💡 Smart režim: Stahuji dočasný zvuk pro přepis...")
                    self.options["yt_download_audio"] = True
                    force_audio_delete = True

                fmt = self._get_url_format(
                    url,
                    "bestvideo[ext=webm]+bestaudio[ext=webm]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best",
                )
                try:
                    yt = self.download_video_url(url, format_string=fmt)
                except Exception as e:
                    self.log(f"❌ Chyba stahování: {e}")
                    yt = {"folder": None, "video_path": None, "audio_path": None}
                finally:
                    if force_audio_delete:
                        self.options["yt_download_audio"] = False

                yt_audios = [a for a in (yt.get("audio_files") or []) if a and os.path.exists(a)]
                if not yt_audios and yt.get("audio_path") and os.path.exists(yt["audio_path"]):
                    yt_audios = [yt["audio_path"]]

                if yt_audios:
                    for aud in yt_audios:
                        audio_targets.append((aud, force_audio_delete))
                        if yt.get("folder") and aud not in self.yt_folder_map:
                            self.yt_folder_map[aud] = Path(yt["folder"])
                else:
                    yt_vids = [v for v in (yt.get("downloaded_files") or []) if v and os.path.exists(v)]
                    if not yt_vids and yt.get("video_path") and os.path.exists(yt["video_path"]):
                        yt_vids = [yt["video_path"]]
                    for vid in yt_vids:
                        if self.stop_flag:
                            break
                        self.log(f"🎵 Extrahuji audio z videa pro přepis: {Path(vid).name}")
                        wav = self._extract_temp_wav(vid)
                        if wav:
                            audio_targets.append((wav, True))
                            if yt.get("folder"):
                                self.yt_folder_map[wav] = Path(yt["folder"])

                if not audio_targets:
                    self.item_finished_signal.emit(filepath, False)
                    continue
            else:
                if os.path.exists(filepath):
                    audio_targets.append((filepath, False))
                    stem = Path(filepath).stem
                    safe = re.sub(r'[\\/*?:"<>|]', "", stem).strip()[:60].rstrip("._") or "prepis"
                    local_folder = Path(self.output_folder) / safe
                    local_folder.mkdir(parents=True, exist_ok=True)
                    self.yt_folder_map[filepath] = local_folder
                else:
                    self.log(f"⚠️ Soubor neexistuje: {filepath}")
                    self.item_finished_signal.emit(filepath, False)
                    continue

            stopped_by_user = False
            for sub_idx, (actual_audio, should_delete) in enumerate(audio_targets, 1):
                if self.stop_flag:
                    stopped_by_user = True
                    break
                try:
                    file_start = time.time()
                    base_name = Path(actual_audio).stem
                    if base_name in ("video", "audio"):
                        base_name = "prepis"
                    short_name = Path(actual_audio).name
                    sub_prefix = f" ({sub_idx}/{len(audio_targets)})" if len(audio_targets) > 1 else ""
                    self.log(f"🎤 [{curr_idx}/{total_in_queue}]{sub_prefix} {short_name}")

                    lang_param = language.lower() if language.lower() != "auto" else None

                    import tqdm as _tqdm_mod  # type: ignore
                    _orig_tqdm_cls = _tqdm_mod.tqdm
                    _prog_sig = self.progress_signal
                    _worker = self

                    class _WhisperProgress:
                        def __init__(self, *args, total=None, disable=False, **kwargs):
                            self.total = total or 0
                            self.n = 0
                            self._start = time.time()

                        def __enter__(self):
                            if self.total > 0:
                                _prog_sig.emit(0.1, "", "")
                            return self

                        def __exit__(self, *exc):
                            _prog_sig.emit(0.0, "", "")

                        def update(self, n=1):
                            if _worker.stop_flag:
                                raise TranscribeStopped()
                            self.n += n
                            if self.total > 0:
                                pct = min(self.n / self.total * 100.0, 100.0)
                                el = time.time() - self._start
                                if el > 0.5:
                                    rate = self.n / el
                                    rem = (self.total - self.n) / rate if rate > 0 else 0
                                    _prog_sig.emit(pct, f"{rate:.0f}f/s", f"{int(rem // 60):02d}:{int(rem % 60):02d}")

                        def close(self):
                            pass

                    _tqdm_mod.tqdm = _WhisperProgress
                    try:
                        result = self.whisper_model.transcribe(
                            load_audio_hidden(actual_audio),
                            language=lang_param,
                            verbose=False,
                            fp16=self._whisper_fp16,
                        )
                    finally:
                        _tqdm_mod.tqdm = _orig_tqdm_cls
                        self.progress_signal.emit(0.0, "", "")

                    file_elapsed = time.time() - file_start
                    total_duration += file_elapsed
                    self.log(f"   Jazyk: {result.get('language', '?')} | Čas: {format_duration(file_elapsed)}")

                    target_folder = self.yt_folder_map.get(actual_audio)
                    self.export_results(base_name, result, target_folder)
                    succeeded += 1
                    item_success = True

                    if should_delete and os.path.exists(actual_audio):
                        try:
                            os.remove(actual_audio)
                        except OSError:
                            pass

                except TranscribeStopped:
                    self.log("⏹ Přepis přerušen tlačítkem STOP.")
                    if should_delete and os.path.exists(actual_audio):
                        try:
                            os.remove(actual_audio)
                        except OSError:
                            pass
                    stopped_by_user = True
                    break
                except Exception as e:
                    self.log(_friendly_transcribe_error(actual_audio, e))

            if not item_success:
                # Nepovedený přepis nemá nechávat prázdnou složku (např. u němého videa)
                for target, _del in audio_targets:
                    folder = self.yt_folder_map.get(target)
                    if folder is not None:
                        _remove_dir_if_empty(folder)

            self.item_finished_signal.emit(filepath, item_success)
            if stopped_by_user:
                break

        session_elapsed = time.time() - session_start
        self.log("━" * 40)
        self.log(f"✨ HOTOVO! {succeeded} položek za {format_duration(session_elapsed)}")
        self.log("━" * 40)
        self._finished_emitted = True
        self.finished_signal.emit(succeeded, total_duration)

    def _mp3_from(self, src_path: str, out_folder: Path, from_video: bool, name: str = "audio") -> Optional[str]:
        ffmpeg_exe = get_ffmpeg_exe()
        if not ffmpeg_exe:
            self.log("   ⚠️ ffmpeg nedostupný")
            return None
        mp3_path = str(out_folder / (name + ".mp3"))
        cmd = [ffmpeg_exe, "-y", "-i", src_path]
        if from_video:
            cmd += ["-vn"]
        cmd += ["-q:a", "0", "-map", "a", mp3_path]
        dur = self._get_media_duration(ffmpeg_exe, src_path)
        rc = self._run_ffmpeg_with_progress(
            ffmpeg_exe,
            cmd,
            label="MP3",
            duration=dur,
            timeout=max(600, int(dur / 20) + 120),
        )
        if rc == 0 and os.path.exists(mp3_path):
            return mp3_path
        if os.path.exists(mp3_path):
            try:
                os.remove(mp3_path)
            except OSError:
                pass
        return None

    def download_video_url(
        self,
        url: str,
        format_string: Optional[str] = None,
        allow_playlist: Optional[bool] = None,
        max_videos: int = 0,
    ) -> Dict[str, Any]:
        import yt_dlp as _ydl  # type: ignore

        self.log(f"⬇️ Stahuji: {url[:60]}...")
        dl_vid = self.options.get("yt_download_video", True)
        dl_aud = self.options.get("yt_download_audio", True)
        if not dl_aud and not dl_vid:
            return {"folder": None, "video_path": None, "audio_path": None}

        url_lower = url.lower()
        is_youtube = "youtube.com" in url_lower or "youtu.be" in url_lower
        is_tiktok = "tiktok.com" in url_lower or "vm.tiktok.com" in url_lower

        is_collection_url = is_collection_url_for(url_lower)
        if allow_playlist is None:
            allow_playlist = self.options.get("allow_playlist", None)

        if allow_playlist is True:
            is_playlist = True
        elif allow_playlist is False:
            is_playlist = False
        else:
            is_playlist = is_collection_url or (max_videos > 1)

        ts = int(time.time())
        video_folder = Path(self.output_folder) / f"{ts}_{uuid.uuid4().hex[:6]}"
        video_folder.mkdir(parents=True, exist_ok=True)

        def _hook(d):
            if self.stop_flag:
                raise _ydl.utils.DownloadCancelled("Zastaveno")
            status = d.get("status", "")
            if status == "downloading":
                tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                down = d.get("downloaded_bytes") or 0
                spd = d.get("speed") or 0
                eta = d.get("eta") or 0
                pct = (down / tot * 100.0) if tot > 0 else 0.0
                if spd >= 1_048_576:
                    spd_s = f"{spd / 1_048_576:.1f} MiB/s"
                elif spd >= 1024:
                    spd_s = f"{spd / 1024:.0f} KiB/s"
                else:
                    spd_s = f"{int(spd)} B/s" if spd else ""
                size_s = f"{down / 1_048_576:.1f} MB / {tot / 1_048_576:.1f} MB" if tot > 0 else ""
                if eta >= 3600:
                    h, rem = divmod(int(eta), 3600)
                    m, s = divmod(rem, 60)
                    eta_s = f"{h}:{m:02d}:{s:02d}"
                elif eta > 0:
                    m, s = divmod(int(eta), 60)
                    eta_s = f"{m:02d}:{s:02d}"
                else:
                    eta_s = ""
                parts = [p for p in [size_s, spd_s, f"ETA {eta_s}" if eta_s else ""] if p]
                self.progress_signal.emit(min(pct, 100.0), "  •  ".join(parts), "")
            elif status == "finished":
                self.progress_signal.emit(100.0, "✅ Staženo", "")

        ffmpeg_path = get_ffmpeg_exe()
        curl_ok, impersonate = check_curl_cffi()
        cookie_tuple = browser_cookie_tuple(str(self.options.get("cookies_browser") or ""))

        base_opts: Dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": not is_playlist,
            "retries": 30,
            "fragment_retries": 30,
            "socket_timeout": 30,
            "http_chunk_size": 10_485_760,
            "progress_hooks": [_hook],
            # Průběh se ukazuje v okně přes progress_hooks; textový ukazatel by jen zaplevelil konzoli / výstup JSON.
            "noprogress": True,
            "js_runtimes": get_js_runtimes(),
            # Pojistka i pro playlisty a kanály: živé přenosy (nekonečné) a ohlášené premiéry přeskočit.
            "match_filter": _ydl.utils.match_filter_func("!is_live & live_status!=?is_upcoming"),
        }
        if ffmpeg_path:
            base_opts["ffmpeg_location"] = ffmpeg_path
        if cookie_tuple:
            base_opts["cookiesfrombrowser"] = cookie_tuple
            self.log(f"   🍪 Používám cookies z prohlížeče: {cookie_tuple[0]}")
        if is_playlist and max_videos and max_videos > 0:
            base_opts["playlistend"] = int(max_videos)
        if is_tiktok:
            base_opts["http_headers"] = {"User-Agent": _BROWSER_UA, "Referer": "https://www.tiktok.com/"}
            base_opts["extractor_args"] = {"tiktok": {"webpage_download": ["True"]}}
        if curl_ok and not is_youtube and impersonate is not None:
            base_opts["impersonate"] = impersonate

        if is_youtube:
            try:
                subprocess.run(
                    get_yt_dlp_cmd() + ["--rm-cache-dir"],
                    capture_output=True,
                    timeout=10,
                    **SUBPROCESS_FLAGS,
                )
                self.log("   🧹 Cache vymazána")
            except Exception:
                pass
            first_client = get_ordered_yt_clients(get_preferred_yt_client())[0]
            base_opts["extractor_args"] = {"youtube": {"player_client": [first_client]}}

        if not is_playlist:
            try:
                probe_opts = {k: v for k, v in base_opts.items() if k not in ("progress_hooks", "match_filter")}
                with _ydl.YoutubeDL(probe_opts) as ydl:
                    pre = ydl.extract_info(url, download=False, process=False) or {}
                    hops = 0
                    while pre.get("_type") in ("url", "url_transparent") and pre.get("url") and hops < 2:
                        pre = ydl.extract_info(pre["url"], download=False, process=False) or {}
                        hops += 1
                live_status = pre.get("live_status") or ""
                if pre.get("is_live") or live_status in ("is_live", "is_upcoming"):
                    if live_status == "is_upcoming":
                        self.log("   🔴 Video ještě nezačalo (naplánovaná premiéra) — nelze stáhnout.")
                    else:
                        self.log("   🔴 Tohle je ŽIVÝ stream (24/7) — nemá konec, nedá se stáhnout jako soubor.")
                        self.log("      💡 Vyber běžné video s délkou, ne live přenos.")
                    try:
                        video_folder.rmdir()
                    except OSError:
                        pass
                    self.progress_signal.emit(0.0, "", "")
                    return {"folder": None, "video_path": None, "audio_path": None, "refused": "live"}
            except _ydl.utils.DownloadCancelled:
                self.progress_signal.emit(0.0, "", "")
                return {"folder": video_folder, "video_path": None, "audio_path": None}
            except Exception:
                pass

        video_path: Optional[str] = None
        audio_path: Optional[str] = None
        found_vids: List[str] = []

        if dl_vid:
            self.log("   🎬 Stahuji video se zvukem..." if not is_playlist else "   🎬 Stahuji videa ze seznamu / profilu...")
            fmt = (
                format_string
                or "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                   "bestvideo[ext=webm]+bestaudio[ext=webm]/bestvideo+bestaudio/best"
            )
            v_tpl = str(video_folder / "%(title)s [%(id)s].%(ext)s") if is_playlist else str(video_folder / "video.%(ext)s")
            v_opts = {**base_opts, "format": fmt, "outtmpl": v_tpl, "merge_output_format": "mp4"}
            try:
                info = self._ydl_download_with_clients(url, v_opts, is_youtube, "video")
                title = info.get("title", "") if info else ""
                video_folder = self._rename_folder_to_title(video_folder, title)
                for f in sorted(os.listdir(video_folder)):
                    if f.lower().endswith((".mp4", ".mkv", ".webm", ".mov")):
                        found_vids.append(str(video_folder / f))
                if found_vids:
                    video_path = found_vids[0]
                    self.log(f"   ✅ Staženo {len(found_vids)} video soubor(ů)")
                    for path in found_vids:
                        self.media_signal.emit(path, Path(path).stem if is_playlist else (title or Path(path).name))
                else:
                    self.log("   ⚠️ Video soubor nenalezen po stažení")
            except _ydl.utils.DownloadCancelled:
                self.log("   🛑 Stahování zrušeno uživatelem")
                self.progress_signal.emit(0.0, "", "")
                return {"folder": video_folder, "video_path": None, "audio_path": None}
            except Exception as e:
                self.log(f"   ⚠️ Video chyba: {str(e)[:200]}")
                if is_youtube and any(k in str(e).lower() for k in self._BOT_KEYWORDS):
                    self.log(self._YT_RADA)

        audio_files: List[str] = []
        video_had_no_audio = False
        if dl_aud and video_path and os.path.exists(video_path) and not self.stop_flag:
            self.log("   🎵 Extrahuji MP3 přímo ze staženého videa...")
            for path in found_vids:
                if self.stop_flag:
                    break
                mp3 = self._mp3_from(
                    path,
                    video_folder,
                    from_video=True,
                    name=Path(path).stem if is_playlist else "audio",
                )
                if mp3:
                    audio_files.append(mp3)
                    self.yt_folder_map[mp3] = video_folder
                    self.log(f"   ✅ Audio: {Path(mp3).name}")
                    self.media_signal.emit(mp3, Path(mp3).stem if is_playlist else Path(video_folder).name)
                else:
                    self.log("   ℹ️ Zvuková stopa nebyla nalezena (video je pravděpodobně němé / animace)")
            audio_path = audio_files[0] if audio_files else None
            if not audio_files:
                # Video bylo úspěšně staženo, ale nemá zvukovou stopu — nemá smysl stahovat audio podruhé ze sítě
                video_had_no_audio = True

        if dl_aud and not audio_path and not video_had_no_audio and not self.stop_flag:
            self.log("   🎵 Stahuji samostatné audio ze sítě...")
            a_tpl = str(video_folder / ("%(title)s [%(id)s].audio.%(ext)s" if is_playlist else "audio.%(ext)s"))
            a_opts = {
                **base_opts,
                "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio",
                "outtmpl": a_tpl,
            }
            try:
                a_info = self._ydl_download_with_clients(url, a_opts, is_youtube, "audio")
                if not dl_vid:
                    video_folder = self._rename_folder_to_title(video_folder, (a_info or {}).get("title", ""))
                raw_files = [
                    video_folder / f
                    for f in sorted(os.listdir(video_folder))
                    if (f.startswith("audio.") or (is_playlist and ".audio." in f))
                    and Path(f).suffix.lower() in MEDIA_EXTS
                ]
                for raw in raw_files:
                    if self.stop_flag:
                        break
                    saved = str(raw)
                    if raw.suffix.lower() != ".mp3":
                        self.log("   🎵 Konvertuji do MP3...")
                        name = raw.stem.removesuffix(".audio") if is_playlist else "audio"
                        mp3 = self._mp3_from(str(raw), video_folder, from_video=False, name=name)
                        if mp3:
                            if os.path.abspath(mp3) != os.path.abspath(raw):
                                try:
                                    raw.unlink()
                                except OSError:
                                    pass
                            saved = mp3
                    audio_files.append(saved)
                    self.yt_folder_map[saved] = video_folder
                    self.log(f"   ✅ Audio: {Path(saved).name}")
                    self.media_signal.emit(
                        saved,
                        Path(saved).stem if is_playlist else ((a_info or {}).get("title", "") or Path(video_folder).name),
                    )
                audio_path = audio_files[0] if audio_files else None
                if not audio_path:
                    self.log("   ⚠️ Audio soubor nenalezen")
            except _ydl.utils.DownloadCancelled:
                self.log("   🛑 Stahování zrušeno uživatelem")
                self.progress_signal.emit(0.0, "", "")
            except Exception as e:
                self.log(f"   ⚠️ Audio chyba: {str(e)[:200]}")
                if is_youtube and any(k in str(e).lower() for k in self._BOT_KEYWORDS):
                    self.log(self._YT_RADA)

        found_videos: List[str] = []
        if video_folder and os.path.exists(video_folder):
            for f in sorted(os.listdir(video_folder)):
                if (
                    dl_vid
                    and f.lower().endswith((".mp4", ".mkv", ".webm", ".mov"))
                    and not (f.startswith("audio.") or ".audio." in f)
                ):
                    found_videos.append(str(video_folder / f))
        if found_videos and not video_path:
            video_path = found_videos[0]

        # Nepovedené stažení nemá ve výstupní složce nechávat prázdné složky typu 1797702293_40e63c
        if video_folder and _remove_dir_if_empty(video_folder):
            video_folder = None

        self.progress_signal.emit(0.0, "", "")
        return {
            "folder": video_folder,
            "video_path": video_path,
            "downloaded_files": found_videos,
            "count": len(found_videos) if dl_vid else len(audio_files),
            "is_playlist": is_playlist,
            "audio_path": audio_path,
            "audio_files": audio_files,
        }

    def _ydl_download_with_clients(self, url: str, opts: dict, is_youtube: bool, label: str):
        import yt_dlp as _ydl  # type: ignore

        clients = get_ordered_yt_clients(get_preferred_yt_client()) if is_youtube else (None,)
        last_exc = None
        cookies_disabled_fallback = False

        for i, client in enumerate(clients):
            if self.stop_flag:
                raise _ydl.utils.DownloadCancelled("Zastaveno")
            attempt = dict(opts)
            if cookies_disabled_fallback:
                attempt.pop("cookiesfrombrowser", None)
            attempt["js_runtimes"] = get_js_runtimes()
            if client:
                attempt["extractor_args"] = {"youtube": {"player_client": [client]}}
                self.log(f"   📡 Klient: {client}" if i == 0 else f"   🔄 Klient: {client}")
            try:
                with _ydl.YoutubeDL(attempt) as ydl:
                    info = ydl.extract_info(url, download=True)
                if client:
                    set_preferred_yt_client(client)
                    self.yt_client_succeeded.emit(client)
                return info
            except _ydl.utils.DownloadCancelled:
                raise
            except Exception as e:
                if "cookiesfrombrowser" in attempt and _looks_like_cookie_error(e):
                    self.log("   ⚠️ Cookies z prohlížeče nelze načíst — zkouším bez cookies…")
                    cookies_disabled_fallback = True
                    attempt.pop("cookiesfrombrowser", None)
                    try:
                        with _ydl.YoutubeDL(attempt) as ydl:
                            info = ydl.extract_info(url, download=True)
                        if client:
                            set_preferred_yt_client(client)
                            self.yt_client_succeeded.emit(client)
                        return info
                    except _ydl.utils.DownloadCancelled:
                        raise
                    except Exception as e2:
                        e = e2
                last_exc = e
                looks_like_block = any(k in str(e).lower() for k in self._BOT_KEYWORDS)
                if client and looks_like_block and i < len(clients) - 1:
                    self.log(f"   🚫 {label}: klient {client} neprošel, zkouším další…")
                    time.sleep(2 + i)
                    continue
                raise
        if last_exc:
            raise last_exc
        return None

    def _get_media_duration(self, ffmpeg_exe: str, filepath: str) -> float:
        try:
            r = subprocess.run(
                [ffmpeg_exe, "-i", filepath, "-hide_banner"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                **SUBPROCESS_FLAGS,
            )
            m = re.search(r"Duration:\s+(\d+):(\d+):([\d.]+)", r.stderr)
            if m:
                return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
        except Exception:
            pass
        return 0.0

    def _run_ffmpeg_with_progress(
        self,
        ffmpeg_exe: str,
        cmd: List[str],
        label: str = "ffmpeg",
        duration: float = 0.0,
        timeout: int = 600,
    ) -> int:
        prog_cmd = [cmd[0], "-nostdin", "-progress", "pipe:1"] + cmd[1:]
        proc = subprocess.Popen(
            prog_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            **SUBPROCESS_FLAGS,
        )
        start_time = time.time()
        deadline = start_time + timeout
        cur = 0.0
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                if self.stop_flag or time.time() > deadline:
                    proc.kill()
                    self.progress_signal.emit(0.0, "", "")
                    return -1
                line = line.strip()
                if line.startswith("out_time="):
                    ts = line.split("=", 1)[1].strip()
                    try:
                        p = ts.split(":")
                        cur = int(p[0]) * 3600 + int(p[1]) * 60 + float(p[2])
                    except (ValueError, IndexError):
                        pass
                    if duration > 0 and cur > 0:
                        pct = min(cur / duration * 100.0, 100.0)
                        el = time.time() - start_time
                        if el > 0.5:
                            sx = cur / el
                            rem = (duration - cur) / sx if sx > 0 else 0
                            m, s = divmod(int(rem), 60)
                            self.progress_signal.emit(pct, f"{sx:.1f}x", f"{m:02d}:{s:02d}")
                        else:
                            self.progress_signal.emit(pct, label, "")
                    else:
                        self.progress_signal.emit(-1.0, label, "")
                elif line.startswith("progress=end"):
                    break
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except OSError:
                pass
        finally:
            self.progress_signal.emit(0.0, "", "")
        return proc.returncode if proc.returncode is not None else -1

    def _rename_folder_to_title(self, folder: Path, title: str) -> Path:
        if not title:
            return folder
        safe = re.sub(r'[\\/*?:"<>|]', "", title).strip()
        safe = re.sub(r"\s+", "_", safe)[:60].rstrip("._")
        if not safe:
            return folder
        new_folder = Path(self.output_folder) / safe
        counter = 2
        base_nf = str(new_folder)
        while new_folder.exists() and str(new_folder) != str(folder):
            new_folder = Path(f"{base_nf}_{counter}")
            counter += 1
        try:
            folder.rename(new_folder)
            return new_folder
        except Exception:
            return folder

    def export_results(self, base_name: str, result: dict, target_folder=None):
        out_dir = Path(target_folder) if target_folder else Path(self.output_folder)
        out_dir.mkdir(parents=True, exist_ok=True)
        segments = result.get("segments", [])
        full_text = result.get("text", "")
        if base_name in ("audio", "video"):
            base_name = "prepis"

        if self.options.get("export_txt", True):
            path = out_dir / f"{base_name}.txt"
            path.write_text(full_text, encoding="utf-8")
            self.exported_files.append(str(path))
            self.log(f"   💾 {path.name}")
        if self.options.get("export_srt", True):
            path = out_dir / f"{base_name}.srt"
            with open(path, "w", encoding="utf-8") as f:
                for i, seg in enumerate(segments, 1):
                    start = self.format_time(seg["start"], ",")
                    end = self.format_time(seg["end"], ",")
                    f.write(f"{i}\n{start} --> {end}\n{seg['text'].strip()}\n\n")
            self.exported_files.append(str(path))
            self.log(f"   💾 {path.name}")
        if self.options.get("export_vtt", False):
            path = out_dir / f"{base_name}.vtt"
            with open(path, "w", encoding="utf-8") as f:
                f.write("WEBVTT\n\n")
                for seg in segments:
                    start = self.format_time(seg["start"], ".")
                    end = self.format_time(seg["end"], ".")
                    f.write(f"{start} --> {end}\n{seg['text'].strip()}\n\n")
            self.exported_files.append(str(path))
            self.log(f"   💾 {path.name}")
        if self.options.get("export_json", False):
            path = out_dir / f"{base_name}.json"
            payload = {
                "text": full_text,
                "language": result.get("language", "?"),
                "segments": [
                    {"start": s["start"], "end": s["end"], "text": s["text"].strip()}
                    for s in segments
                ],
            }
            path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            self.exported_files.append(str(path))
            self.log(f"   💾 {path.name}")

    @staticmethod
    def format_time(seconds: float, sep: str) -> str:
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        ms = int((seconds % 1) * 1000)
        return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def download_media(
    url: str,
    output_dir: str = "",
    download_video: bool = True,
    download_audio: bool = True,
    format_string: str = "",
    max_videos: int = 0,
    allow_playlist: Optional[bool] = None,
    cookies_browser: str = "Žádné",
) -> Dict[str, Any]:
    out_dir = output_dir or load_config().get("output_dir") or str(default_output_dir())
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    urls = re.findall(r'https?://[^\s,;"\'<>]+', url) if url else []
    if not urls:
        return {"success": False, "url": url, "error": "Nebylo zadáno žádné platné URL ke stažení."}

    worker = TranscribeWorker(
        [f"YT:{u}" for u in urls],
        {
            "yt_download_video": download_video,
            "yt_download_audio": download_audio,
            "allow_playlist": allow_playlist,
            "cookies_browser": cookies_browser,
        },
        out_dir,
        url_formats={u: format_string for u in urls} if format_string else {},
    )
    logs: List[str] = []
    worker.log_signal.connect(logs.append)
    try:
        if len(urls) == 1:
            res = worker.download_video_url(
                urls[0],
                format_string=format_string,
                allow_playlist=allow_playlist,
                max_videos=max_videos,
            )
            vid = res.get("video_path")
            aud = res.get("audio_path")
            all_files = res.get("downloaded_files") or ([vid] if vid else [])
            audio_files = res.get("audio_files") or ([aud] if aud else [])
            count = max(len(all_files), len(audio_files))
            if vid or aud or count > 0:
                if count > 1:
                    msg = f"Staženo {count} položek do složky: {res.get('folder')}"
                else:
                    done = "video i audio" if (vid and aud) else ("video" if vid else "audio")
                    msg = f"Staženo {done} do složky: {res.get('folder')}"
                return {
                    "success": True,
                    "url": urls[0],
                    "folder": str(res.get("folder")),
                    "video_file": str(vid) if vid else (str(all_files[0]) if all_files else None),
                    "video_files": [str(f) for f in all_files],
                    "count": count,
                    "audio_file": str(aud) if aud else None,
                    "audio_files": [str(f) for f in audio_files],
                    "output_dir": out_dir,
                    "message": msg,
                    "logs": logs[-12:],
                }
            if res.get("refused") == "live":
                return {
                    "success": False,
                    "url": urls[0],
                    "error": "Tohle je živý stream / naplánovaná premiéra — nedá se stáhnout jako soubor.",
                    "reason": "live_stream",
                    "logs": logs[-12:],
                }
            return {
                "success": False,
                "url": urls[0],
                "error": "Stahování nedokončilo žádný soubor (video ani audio).",
                "logs": logs[-12:],
            }

        all_downloaded: List[str] = []
        all_audio: List[str] = []
        count = 0
        failures = []
        last_folder = None
        for single_url in urls:
            if worker.stop_flag:
                break
            sub_res = worker.download_video_url(
                single_url,
                format_string=format_string,
                allow_playlist=allow_playlist,
                max_videos=max_videos,
            )
            sub_files = sub_res.get("downloaded_files") or ([sub_res.get("video_path")] if sub_res.get("video_path") else [])
            sub_audio = sub_res.get("audio_files") or ([sub_res.get("audio_path")] if sub_res.get("audio_path") else [])
            all_downloaded.extend([str(f) for f in sub_files if f])
            all_audio.extend([str(f) for f in sub_audio if f])
            count += max(len(sub_files), len(sub_audio))
            if not sub_files and not sub_audio:
                failures.append({"url": single_url, "reason": sub_res.get("refused") or "download_failed"})
            if sub_res.get("folder"):
                last_folder = sub_res["folder"]

        if all_downloaded or all_audio:
            return {
                "success": True,
                "urls": urls,
                "folder": str(last_folder or out_dir),
                "video_file": all_downloaded[0] if all_downloaded else None,
                "video_files": all_downloaded,
                "audio_file": all_audio[0] if all_audio else None,
                "audio_files": all_audio,
                "count": count,
                "partial": bool(failures),
                "failures": failures,
                "output_dir": out_dir,
                "message": f"Dávkové stahování: staženo {count} položek." + (f" Selhalo {len(failures)} URL." if failures else ""),
                "logs": logs[-12:],
            }
        return {
            "success": False,
            "urls": urls,
            "error": "Žádné ze zadaných videí se nepodařilo stáhnout.",
            "logs": logs[-12:],
        }
    except Exception as e:
        return {"success": False, "url": url, "error": f"Chyba při stahování: {e}", "logs": logs[-12:]}


def transcribe_media(
    source: str,
    model: str = "small",
    language: str = "Czech",
    export_txt: bool = True,
    export_srt: bool = True,
    export_vtt: bool = False,
    export_json: bool = False,
    output_dir: str = "",
    cookies_browser: str = "Žádné",
) -> Dict[str, Any]:
    out_dir = output_dir or load_config().get("output_dir") or str(default_output_dir())
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    item = f"YT:{source}" if (source.startswith("http://") or source.startswith("https://")) else source
    worker = TranscribeWorker(
        [item],
        {
            "model": model,
            "language": language,
            "export_txt": export_txt,
            "export_srt": export_srt,
            "export_vtt": export_vtt,
            "export_json": export_json,
            "yt_download_video": False,
            "yt_download_audio": True,
            "cookies_browser": cookies_browser,
        },
        out_dir,
    )
    logs: List[str] = []
    worker.log_signal.connect(logs.append)
    worker.run()

    # Úspěch = tento běh skutečně uložil přepis (dřív se hledal "nějaký nedávný .txt" ve složce,
    # takže u chybějícího souboru nebo němého videa to hlásilo úspěch s textem z jiného souboru).
    exported = [Path(p) for p in worker.exported_files if Path(p).is_file()]
    txt_path = next((p for p in exported if p.suffix == ".txt"), None)
    srt_path = next((p for p in exported if p.suffix == ".srt"), None)

    text_preview = ""
    if txt_path is not None:
        try:
            text_preview = txt_path.read_text(encoding="utf-8", errors="ignore")[:600]
        except OSError:
            pass

    res: Dict[str, Any] = {
        "success": bool(exported),
        "source": source,
        "model": model,
        "language": language,
        "output_dir": out_dir,
        "txt_file": str(txt_path) if txt_path else None,
        "srt_file": str(srt_path) if srt_path else None,
        "files": [str(p) for p in exported],
        "text_preview": text_preview,
        "logs": logs[-8:],
    }
    if not exported:
        res["error"] = next(
            (ln.strip() for ln in reversed(logs) if ln.strip().startswith(("❌", "⚠️"))),
            "Přepis se nepodařil.",
        )
    return res
