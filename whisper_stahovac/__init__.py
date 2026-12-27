# -*- coding: utf-8 -*-
"""
Whisper Stahovač & Přepisovač — samostatný přenositelný balíček (Linux + Windows).
"""

APP_NAME = "Whisper Stahovač"
APP_VERSION = "4.1.0"

from .paths import (  # noqa: E402,F401
    AUDIO_FORMATS,
    VIDEO_FORMATS,
    MEDIA_EXTS,
    PLAYER_VIDEO_EXTS,
    YT_CLIENTS,
    get_app_dir,
    get_ffmpeg_exe,
    get_yt_dlp_cmd,
    load_config,
    save_config,
    format_duration,
    is_online,
)

__all__ = [
    "APP_NAME",
    "APP_VERSION",
    "AUDIO_FORMATS",
    "VIDEO_FORMATS",
    "MEDIA_EXTS",
    "PLAYER_VIDEO_EXTS",
    "YT_CLIENTS",
    "get_app_dir",
    "get_ffmpeg_exe",
    "get_yt_dlp_cmd",
    "load_config",
    "save_config",
    "format_duration",
    "is_online",
]
