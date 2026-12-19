# -*- coding: utf-8 -*-
"""
Hlavní GUI aplikace Whisper Stahovač & Přepisovač (bez LLM/Ollamy, plně samostatná a přenositelná).
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set

from PyQt6.QtCore import QEvent, Qt, QTimer, QUrl
from PyQt6.QtGui import QBrush, QColor, QDragEnterEvent, QDropEvent, QIcon, QPainter, QPixmap
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME, APP_VERSION, themes
from .downloader import (
    COOKIES_BROWSERS,
    InfoFetchThread,
    TranscribeWorker,
    set_preferred_yt_client,
)
from .media_player import MediaPlayerPanel, RecentGallery
from .paths import (
    AUDIO_FORMATS,
    MEDIA_EXTS,
    VIDEO_FORMATS,
    default_output_dir,
    get_assets_dir,
    import_portable_background,
    init_runtime_environment,
    load_config,
    open_path_in_file_manager,
    save_config,
)
from .quality_dialog import BatchQualityDialog
from .updater import AutoUpdaterThread


class WhisperWidget(QWidget):
    """Hlavní přenositelný widget pro stahování médií, Whisper přepis a přehrávání."""

    def __init__(self, parent=None, enable_auto_update: bool = True):
        super().__init__(parent)
        self.setObjectName("whisperRoot")
        init_runtime_environment()

        self.config = load_config()
        set_preferred_yt_client(str(self.config.get("preferred_yt_client") or ""))

        self.file_list: List[str] = []
        self.worker: Optional[TranscribeWorker] = None
        self.bg_pixmap: Optional[QPixmap] = None
        self._info_cache: Dict[str, dict] = {}
        self._url_formats: Dict[str, str] = {}
        self._active_fetch: Optional[InfoFetchThread] = None
        self._running_fetches: Set[InfoFetchThread] = set()
        self._updater: Optional[AutoUpdaterThread] = None
        self._current_processing_item: Optional[str] = None

        saved_theme = self.config.get("theme", "Zelená")
        themes.set_current_theme(saved_theme if saved_theme in themes.THEMES else "Zelená")

        self.output_folder = Path(self.config.get("output_dir") or default_output_dir())
        try:
            self.output_folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.output_folder = default_output_dir()
            self.output_folder.mkdir(parents=True, exist_ok=True)

        self._nam = QNetworkAccessManager(self)
        self._pending_thumb_reply: Optional[QNetworkReply] = None

        self.init_ui()
        self.load_background()
        self.update_file_display()
        self.log(f"🌸 {APP_NAME} v{APP_VERSION} připraven!")
        self.log(f"📂 Výstupní složka: {self.output_folder}")
        if enable_auto_update:
            self._start_auto_updater(force=False)

        self._init_gallery_timer = QTimer(self)
        self._init_gallery_timer.setSingleShot(True)
        self._init_gallery_timer.timeout.connect(lambda: self.gallery.set_folder(self.output_folder))
        self._init_gallery_timer.start(800)

        self._refresh_gallery_timer = QTimer(self)
        self._refresh_gallery_timer.setSingleShot(True)
        self._refresh_gallery_timer.timeout.connect(self.gallery.refresh)

    def _start_auto_updater(self, force: bool = False):
        if self._updater is not None and self._updater.isRunning():
            if force:
                self.log("⏳ Aktualizace už probíhá…")
            return
        if not force:
            try:
                if (self.config.get("last_update_check") or "")[:10] == datetime.now().strftime("%Y-%m-%d"):
                    return
            except Exception:
                pass
        try:
            self._updater = AutoUpdaterThread()
            self._updater.log_signal.connect(self.log)
            self._updater.update_checked.connect(self._on_updater_checked)
            self._updater.finished.connect(self._on_updater_finished)
            if hasattr(self, "_btn_update"):
                self._btn_update.setEnabled(False)
            self._updater.start()
        except Exception:
            self._updater = None
            if hasattr(self, "_btn_update"):
                self._btn_update.setEnabled(True)

    def manual_check_updates(self):
        self._start_auto_updater(force=True)

    def _on_updater_checked(self, checked_online: bool):
        if not checked_online:
            return
        try:
            self.config["last_update_check"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            save_config(self.config)
        except Exception:
            pass

    def _on_updater_finished(self):
        if hasattr(self, "_btn_update"):
            self._btn_update.setEnabled(True)

    def _on_yt_client_succeeded(self, client: str):
        if client and self.config.get("preferred_yt_client") != client:
            self.config["preferred_yt_client"] = client
            save_config(self.config)

    def init_ui(self):
        c = themes.get_colors()
        themes.apply_global_tooltip_style(c)
        self.setStyleSheet(themes.build_stylesheet(c))
        self.setAcceptDrops(True)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(14, 14, 14, 14)

        # 1. Panel souborů & URL (s interaktivní frontou QListWidget)
        files_panel = QFrame()
        files_panel.setObjectName("glassPanel")
        files_layout = QVBoxLayout(files_panel)
        files_layout.setSpacing(8)
        files_layout.setContentsMargins(12, 10, 12, 10)

        self.file_list_widget = QListWidget()
        self.file_list_widget.setMaximumHeight(78)
        self.file_list_widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_list_widget.setToolTip("Fronta položek — vyber položku a stiskni Delete pro odebrání, nebo sem přetáhni soubory/URL")
        self.file_list_widget.itemSelectionChanged.connect(self._on_queue_selection_changed)
        self.file_list_widget.installEventFilter(self)
        files_layout.addWidget(self.file_list_widget)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        btn_files = QPushButton("📂 Soubory")
        btn_files.setToolTip("Vybrat jeden nebo více lokálních audio/video souborů")
        btn_files.clicked.connect(self.browse_files)
        btn_row.addWidget(btn_files)

        btn_folder = QPushButton("📁 Složka")
        btn_folder.setToolTip("Přidat všechny mediální soubory ze složky")
        btn_folder.clicked.connect(self.browse_folder)
        btn_row.addWidget(btn_folder)

        btn_row.addStretch()

        self.lbl_count = QLabel("0 ve frontě")
        self.lbl_count.setObjectName("dimLabel")
        btn_row.addWidget(self.lbl_count)

        self.btn_remove_selected = QPushButton("✕ Odebrat")
        self.btn_remove_selected.setObjectName("grayButton")
        self.btn_remove_selected.setToolTip("Odebrat vybrané položky z fronty (klávesa Delete)")
        self.btn_remove_selected.setEnabled(False)
        self.btn_remove_selected.clicked.connect(self.remove_selected_items)
        btn_row.addWidget(self.btn_remove_selected)

        btn_clear = QPushButton("🗑 Vyčistit")
        btn_clear.setObjectName("grayButton")
        btn_clear.setToolTip("Vyprázdnit celou frontu")
        btn_clear.clicked.connect(self.clear_files)
        btn_row.addWidget(btn_clear)
        files_layout.addLayout(btn_row)

        url_row = QHBoxLayout()
        url_row.setSpacing(8)
        lbl_url = QLabel("URL:")
        lbl_url.setObjectName("dimLabel")
        url_row.addWidget(lbl_url)

        self.entry_url = QLineEdit()
        self.entry_url.setPlaceholderText("Vlož jedno nebo více YouTube / TikTok / Vimeo URL a stiskni Enter")
        self.entry_url.returnPressed.connect(lambda: self.add_url())
        url_row.addWidget(self.entry_url)

        btn_add = QPushButton("+ Přidat")
        btn_add.setToolTip("Přidat zadané URL do fronty ke stažení")
        btn_add.clicked.connect(lambda: self.add_url())
        url_row.addWidget(btn_add)

        btn_paste = QPushButton("📋 Ze schránky")
        btn_paste.setToolTip("Vložit všechny odkazy ze schránky (i více odkazů najednou)")
        btn_paste.clicked.connect(lambda: self.paste_from_clipboard())
        url_row.addWidget(btn_paste)
        files_layout.addLayout(url_row)

        layout.addWidget(files_panel)

        # 2. Nastavení & Ovládání
        settings_panel = QFrame()
        settings_panel.setObjectName("glassPanel")
        settings_layout = QVBoxLayout(settings_panel)
        settings_layout.setSpacing(8)
        settings_layout.setContentsMargins(12, 10, 12, 10)

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        row1.addWidget(QLabel("Model:"))
        self.combo_model = QComboBox()
        self.combo_model.addItems(["tiny", "base", "small", "medium", "large", "large-v3", "turbo"])
        saved_model = self.config.get("model", "small")
        if self.combo_model.findText(saved_model) >= 0:
            self.combo_model.setCurrentText(saved_model)
        self.combo_model.setToolTip("Model Whisperu pro přepis řeči (small = rychlý, turbo = velmi rychlý & přesný)")
        row1.addWidget(self.combo_model)

        row1.addWidget(QLabel("Jazyk:"))
        self.combo_lang = QComboBox()
        self.combo_lang.addItems([
            "Czech", "Auto", "Slovak", "English", "German",
            "French", "Spanish", "Polish", "Russian", "Japanese",
        ])
        self.combo_lang.setCurrentText(self.config.get("language", "Czech"))
        row1.addWidget(self.combo_lang)

        row1.addWidget(QLabel("Cookies:"))
        self.combo_cookies = QComboBox()
        self.combo_cookies.addItems(list(COOKIES_BROWSERS))
        saved_cookies = str(self.config.get("cookies_browser") or "Žádné")
        if self.combo_cookies.findText(saved_cookies) >= 0:
            self.combo_cookies.setCurrentText(saved_cookies)
        self.combo_cookies.setToolTip(
            "Volitelné cookies z tvého prohlížeče pro yt-dlp (pro videa, která vyžadují tvoje přihlášení)"
        )
        row1.addWidget(self.combo_cookies)
        row1.addStretch()

        # Animované logo krásenky (přepínač barevných motivů)
        self.logo = themes.MimosaLogo(size_px=44)
        self.logo_container = QToolButton()
        self.logo_container.setFixedSize(48, 48)
        self.logo_container.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logo_container.setStyleSheet("QToolButton { background: transparent; border: none; padding: 0; }")
        self.logo_container.setToolTip(f"Téma: {themes.CURRENT_THEME}\nKliknutím změníš barevné téma")
        self.logo.setParent(self.logo_container)
        self.logo.move(2, 2)
        self.logo_container.clicked.connect(self.cycle_theme)
        row1.addWidget(self.logo_container, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.lbl_brand = QLabel("Whisper")
        self.lbl_brand.setStyleSheet("""
            color: #dc64a0;
            font-family: 'Monotype Corsiva', 'Brush Script MT', 'Segoe Script', 'URW Chancery L', cursive;
            font-size: 20px;
            font-style: italic;
            font-weight: bold;
            padding-left: 2px;
            background: transparent;
        """)
        row1.addWidget(self.lbl_brand, alignment=Qt.AlignmentFlag.AlignVCenter)

        btn_bg = QToolButton()
        btn_bg.setText("🖤")
        btn_bg.setFixedSize(28, 28)
        btn_bg.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_bg.setToolTip("Nastavit nebo odebrat obrázek pozadí")
        btn_bg.setStyleSheet("QToolButton { background: transparent; border: none; font-size: 16px; } QToolButton:hover { color: #ff69b4; }")
        btn_bg.clicked.connect(self._open_background_menu)
        self._btn_bg = btn_bg
        row1.addWidget(btn_bg, alignment=Qt.AlignmentFlag.AlignVCenter)
        settings_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        row2.addWidget(QLabel("Export:"))

        self.chk_txt = QCheckBox("TXT")
        self.chk_txt.setChecked(bool(self.config.get("export_txt", True)))
        row2.addWidget(self.chk_txt)

        self.chk_srt = QCheckBox("SRT")
        self.chk_srt.setChecked(bool(self.config.get("export_srt", True)))
        row2.addWidget(self.chk_srt)

        self.chk_vtt = QCheckBox("VTT")
        self.chk_vtt.setChecked(bool(self.config.get("export_vtt", False)))
        row2.addWidget(self.chk_vtt)

        self.chk_json = QCheckBox("JSON")
        self.chk_json.setChecked(bool(self.config.get("export_json", False)))
        row2.addWidget(self.chk_json)

        row2.addSpacing(4)
        self.chk_video = QCheckBox("Video")
        self.chk_video.setChecked(bool(self.config.get("yt_download_video", True)))
        row2.addWidget(self.chk_video)

        self.chk_mp3 = QCheckBox("MP3")
        self.chk_mp3.setChecked(bool(self.config.get("yt_download_audio", True)))
        row2.addWidget(self.chk_mp3)

        self.chk_playlist = QCheckBox("Playlist")
        self.chk_playlist.setChecked(bool(self.config.get("yt_download_playlist", False)))
        self.chk_playlist.setToolTip(
            "Vynutí stažení celého playlistu i u odkazu watch?v=...&list=...\n"
            "(Samostatné odkazy na /playlist nebo profily /users/ se stahují jako kolekce automaticky)"
        )
        row2.addWidget(self.chk_playlist)

        lbl_sub = QLabel("Stahovač · Přepis")
        lbl_sub.setStyleSheet("color: rgba(220, 100, 160, 180); font-size: 12px; font-weight: bold; background: transparent;")
        row2.addWidget(lbl_sub, alignment=Qt.AlignmentFlag.AlignVCenter)
        row2.addStretch()

        self.btn_start = QPushButton("⭐ Nejlepší (auto)")
        self.btn_start.setFixedHeight(32)
        self.btn_start.setMinimumWidth(130)
        self.btn_start.clicked.connect(self.start_transcribe)
        row2.addWidget(self.btn_start)

        self.btn_quality = QPushButton("🎬 Vybrat kvalitu")
        self.btn_quality.setFixedHeight(32)
        self.btn_quality.setMinimumWidth(124)
        self.btn_quality.clicked.connect(self._open_quality_dialog)
        self.btn_quality.setEnabled(False)
        row2.addWidget(self.btn_quality)

        self.btn_stop = QPushButton("STOP")
        self.btn_stop.setObjectName("dangerButton")
        self.btn_stop.setFixedSize(64, 32)
        self.btn_stop.clicked.connect(self.stop_transcribe)
        row2.addWidget(self.btn_stop)
        settings_layout.addLayout(row2)

        row3 = QHBoxLayout()
        row3.setSpacing(8)
        row3.addWidget(QLabel("Výstup:"))
        self.entry_output = QLineEdit(str(self.output_folder))
        row3.addWidget(self.entry_output)

        btn_browse_out = QPushButton("📁 Změnit")
        btn_browse_out.setToolTip("Vybrat jinou výstupní složku")
        btn_browse_out.clicked.connect(self.browse_output)
        row3.addWidget(btn_browse_out)

        btn_open_out = QPushButton("📂 Otevřít")
        btn_open_out.setToolTip("Otevřít výstupní složku ve správci souborů")
        btn_open_out.clicked.connect(self._open_output_folder)
        row3.addWidget(btn_open_out)

        settings_layout.addLayout(row3)
        layout.addWidget(settings_panel)

        # 3. Spodní blok: Přehrávač & Galerie vlevo + Log přes celou výšku vpravo
        bottom_widget = QWidget()
        bottom_widget.setStyleSheet("background: transparent;")
        bottom_layout = QHBoxLayout(bottom_widget)
        bottom_layout.setSpacing(10)
        bottom_layout.setContentsMargins(0, 0, 0, 0)

        thumb_panel = QFrame()
        thumb_panel.setObjectName("glassPanel")
        thumb_panel.setMinimumWidth(270)
        thumb_vbox = QVBoxLayout(thumb_panel)
        thumb_vbox.setSpacing(6)
        thumb_vbox.setContentsMargins(10, 10, 10, 10)

        self.thumb_img_label = QLabel("🎬")
        self.thumb_img_label.setFixedSize(240, 135)
        self.thumb_img_label.setScaledContents(True)
        self.thumb_img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.player = MediaPlayerPanel(
            self.thumb_img_label,
            parent=self,
            media_directory_provider=lambda: self.entry_output.text().strip() or str(self.output_folder),
        )
        self.player.set_volume(self.config.get("player_volume", 80))
        self.player.set_speed(self.config.get("player_speed", "1.0x"))
        thumb_vbox.addWidget(self.player)

        self.thumb_title_label = QLabel("Zadej URL nebo přetáhni média...")
        self.thumb_title_label.setWordWrap(True)
        self.thumb_title_label.setMaximumWidth(320)
        thumb_vbox.addWidget(self.thumb_title_label)

        self.thumb_meta_label = QLabel("")
        self.thumb_meta_label.setWordWrap(True)
        self.thumb_meta_label.setMaximumWidth(320)
        self.thumb_meta_label.setVisible(False)
        thumb_vbox.addWidget(self.thumb_meta_label)

        self._dl_progress_bar = QProgressBar()
        self._dl_progress_bar.setRange(0, 1000)
        self._dl_progress_bar.setValue(0)
        self._dl_progress_bar.setTextVisible(False)
        self._dl_progress_bar.setFixedHeight(18)
        self._dl_progress_bar.setVisible(False)
        thumb_vbox.addWidget(self._dl_progress_bar)

        self._dl_info_label = QLabel("")
        self._dl_info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._dl_info_label.setMaximumWidth(280)
        self._dl_info_label.setVisible(False)
        thumb_vbox.addWidget(self._dl_info_label, alignment=Qt.AlignmentFlag.AlignHCenter)

        self.gallery = RecentGallery(self)
        self.gallery.set_cleared_after(float(self.config.get("gallery_cleared_at", 0.0) or 0.0))
        self.gallery.play_requested.connect(self._on_gallery_play)
        self.gallery.clear_player_requested.connect(self._on_gallery_clear_player)
        self.gallery.history_cleared.connect(self._on_gallery_history_cleared)
        self.gallery.log_requested.connect(self.log)
        thumb_vbox.addWidget(self.gallery, 1)

        # Pravý panel: plný Log operací + ruční aktualizace yt-dlp
        log_panel = QFrame()
        log_panel.setObjectName("glassPanel")
        log_outer = QVBoxLayout(log_panel)
        log_outer.setSpacing(4)
        log_outer.setContentsMargins(10, 8, 10, 8)

        log_header = QHBoxLayout()
        log_header.setSpacing(6)
        self.lbl_pulse = QLabel("●")
        self.lbl_pulse.setFixedWidth(16)
        self.lbl_pulse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_pulse.setToolTip("Vymazat log")
        self.lbl_pulse.mousePressEvent = lambda _e: self.clear_log()
        log_header.addWidget(self.lbl_pulse)

        self.lbl_log_title = QLabel("Log operací — Whisper Stahovač")
        log_header.addWidget(self.lbl_log_title)
        log_header.addStretch()

        self._btn_update = QPushButton("🔄 Aktualizovat yt-dlp")
        self._btn_update.setFixedHeight(22)
        self._btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_update.setToolTip("Ručně zkontrolovat a aktualizovat yt-dlp a mediální knihovny")
        self._btn_update.clicked.connect(self.manual_check_updates)
        log_header.addWidget(self._btn_update)

        btn_clear_log = QToolButton()
        btn_clear_log.setText("🗑")
        btn_clear_log.setFixedSize(22, 22)
        btn_clear_log.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clear_log.setToolTip("Vymazat log operací")
        btn_clear_log.setStyleSheet("""
            QToolButton {
                background: rgba(60, 30, 30, 100); border: 1px solid rgba(100, 50, 50, 80);
                border-radius: 4px; color: #f87171; font-size: 11px;
            }
            QToolButton:hover {
                background: rgba(100, 40, 40, 150); border-color: #ef4444; color: #fca5a5;
            }
        """)
        btn_clear_log.clicked.connect(self.clear_log)
        log_header.addWidget(btn_clear_log)
        log_outer.addLayout(log_header)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setObjectName("logText")
        self.log_text.document().setMaximumBlockCount(2000)
        self.log_text.setFrameShape(QFrame.Shape.NoFrame)
        log_outer.addWidget(self.log_text, 1)

        bottom_layout.addWidget(thumb_panel, 2)
        bottom_layout.addWidget(log_panel, 3)
        layout.addWidget(bottom_widget, 1)

        self._apply_inline_theme_styles(c)

    def eventFilter(self, watched, event):
        if watched is self.file_list_widget and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                self.remove_selected_items()
                return True
        return super().eventFilter(watched, event)

    def _apply_inline_theme_styles(self, c: Dict[str, str]):
        self.thumb_img_label.setStyleSheet(
            f"background: rgba(20,20,30,180); border-radius: 6px; color: {c['text_dim']}; font-size: 28px;"
        )
        self.thumb_title_label.setStyleSheet(
            f"color: {c['text']}; font-size: 12px; font-weight: bold; background: transparent;"
        )
        self.thumb_meta_label.setStyleSheet(
            f"color: {c['text_dim']}; font-size: 10px; background: transparent;"
        )
        self._dl_progress_bar.setStyleSheet(f"""
            QProgressBar {{ background: rgba(0,0,0,120); border: 1px solid {c['accent']}; border-radius: 9px; }}
            QProgressBar::chunk {{ background: {c['accent']}; border-radius: 8px; margin: 1px; }}
        """)
        self._dl_info_label.setStyleSheet(
            f"color: {c['text']}; font-size: 12px; font-weight: bold; background: transparent;"
        )
        self.lbl_pulse.setStyleSheet(f"color: {c['accent']}; font-size: 10px; background: transparent;")
        self.lbl_log_title.setStyleSheet(f"color: {c['text_dim']}; font-size: 11px; background: transparent;")
        self._btn_update.setStyleSheet(f"""
            QPushButton {{
                background: rgba(255, 255, 255, 18); color: {c['text']};
                border: 1px solid {c['accent']}; border-radius: 4px;
                font-size: 10px; font-weight: bold; padding: 1px 8px;
            }}
            QPushButton:hover {{ background: {c['accent']}; color: #000000; }}
            QPushButton:disabled {{ color: #666; border-color: #444; background: transparent; }}
        """)
        self.logo_container.setToolTip(f"Téma: {themes.CURRENT_THEME}\nKliknutím změníš barevné téma")
        self.player.apply_theme(c)
        self.gallery.apply_theme(c)

    def paintEvent(self, event):
        c = themes.get_colors()
        painter = QPainter(self)
        if self.bg_pixmap and not self.bg_pixmap.isNull():
            scaled = self.bg_pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (scaled.width() - self.width()) // 2
            y = (scaled.height() - self.height()) // 2
            painter.drawPixmap(0, 0, scaled, x, y, self.width(), self.height())
            painter.fillRect(self.rect(), QColor(0, 0, 0, 110))
        else:
            painter.fillRect(self.rect(), QColor(c["bg"]))
        painter.end()
        super().paintEvent(event)

    def load_background(self):
        bg_path = self.config.get("bg_path", "")
        if bg_path and os.path.isfile(bg_path):
            pix = QPixmap(bg_path)
            if not pix.isNull():
                self.bg_pixmap = pix
                self.update()
                return
        self.bg_pixmap = None
        self.update()

    def _open_background_menu(self):
        c = themes.get_colors()
        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{ background: rgba(12, 12, 18, 240); border: 1px solid {c['accent']}; border-radius: 8px; padding: 4px; color: {c['text']}; }}
            QMenu::item:selected {{ background: {c['accent']}; color: black; }}
        """)
        act_choose = menu.addAction("🖼 Vybrat obrázek pozadí…")
        act_choose.triggered.connect(self.choose_background)
        act_clear = menu.addAction("✖ Bez obrázku (čistá barva tématu)")
        act_clear.triggered.connect(self.clear_background)
        menu.exec(self._btn_bg.mapToGlobal(self._btn_bg.rect().bottomLeft()))

    def choose_background(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Vyber obrázek pozadí", "", "Obrázky (*.png *.jpg *.jpeg *.webp *.bmp)"
        )
        if path and os.path.isfile(path):
            portable_path = import_portable_background(path)
            self.config["bg_path"] = portable_path
            save_config(self.config)
            self.bg_pixmap = QPixmap(portable_path)
            self.update()
            self.log(f"🖼 Pozadí nastaveno (přenositelně): {Path(path).name}")

    def clear_background(self):
        self.config["bg_path"] = ""
        save_config(self.config)
        self.bg_pixmap = None
        self.update()
        self.log("🎨 Obrázek pozadí odebrán.")

    def log(self, message: str):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.append(f"[{timestamp}] {message}")
        sb = self.log_text.verticalScrollBar()
        sb.setValue(sb.maximum())

    def clear_log(self, *args, **kwargs):
        self.log_text.clear()

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent):
        urls = event.mimeData().urls()
        added = 0
        is_running = self.worker is not None and self.worker.isRunning()
        for url in urls:
            path = url.toLocalFile()
            if path and os.path.isfile(path):
                ext = os.path.splitext(path)[1].lower()
                if ext in MEDIA_EXTS and path not in self.file_list:
                    self.file_list.append(path)
                    if is_running:
                        self.worker.add_item(path)
                    added += 1
            elif path and os.path.isdir(path):
                for f in sorted(os.listdir(path)):
                    fpath = os.path.join(path, f)
                    if os.path.isfile(fpath) and os.path.splitext(f)[1].lower() in MEDIA_EXTS and fpath not in self.file_list:
                        self.file_list.append(fpath)
                        if is_running:
                            self.worker.add_item(fpath)
                        added += 1
            else:
                s = url.toString()
                if s.startswith("http://") or s.startswith("https://"):
                    entry = f"YT:{s}"
                    if entry not in self.file_list:
                        self.file_list.append(entry)
                        if is_running:
                            self.worker.add_item(entry)
                        added += 1
        if added > 0:
            self.update_file_display()
            self._update_quality_btn_state()
            self._offer_to_player([p for p in self.file_list if not p.startswith("YT:")])

    def browse_files(self, *args, **kwargs):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Vyber soubory",
            self.config.get("last_dir", ""),
            f"Média ({AUDIO_FORMATS} {VIDEO_FORMATS});;Vše (*.*)",
        )
        is_running = self.worker is not None and self.worker.isRunning()
        for f in files:
            if f not in self.file_list:
                self.file_list.append(f)
                if is_running:
                    self.worker.add_item(f)
        if files:
            self.config["last_dir"] = str(Path(files[0]).parent)
            save_config(self.config)
        self.update_file_display()
        self._offer_to_player(files)

    def browse_folder(self, *args, **kwargs):
        folder = QFileDialog.getExistingDirectory(self, "Vyber složku", self.config.get("last_dir", ""))
        if folder:
            self.config["last_dir"] = folder
            save_config(self.config)
            added = []
            is_running = self.worker is not None and self.worker.isRunning()
            for f in sorted(os.listdir(folder)):
                fpath = os.path.join(folder, f)
                if os.path.isfile(fpath) and os.path.splitext(f)[1].lower() in MEDIA_EXTS and fpath not in self.file_list:
                    self.file_list.append(fpath)
                    if is_running:
                        self.worker.add_item(fpath)
                    added.append(fpath)
            self.update_file_display()
            self._offer_to_player(added)

    def paste_from_clipboard(self, *args, **kwargs):
        try:
            clip = QApplication.clipboard()
            text = clip.text() if clip else ""
            if text and text.strip():
                self.add_url(text)
            else:
                self.log("⚠️ Ve schránce nebyl nalezen žádný text.")
        except Exception as e:
            self.log(f"⚠️ Chyba čtení schránky: {e}")

    def add_url(self, text: Optional[str] = None, *args, **kwargs):
        if not isinstance(text, str):
            text = None
        raw = (text if text is not None else self.entry_url.text()).strip()
        if not raw:
            return

        urls = re.findall(r"https?://[^\s,;<>'\"`]+", raw)
        if not urls:
            for p in raw.split():
                p_clean = p.strip(",;<>'\"` ")
                if any(d in p_clean.lower() for d in ("youtube.com", "youtu.be", "tiktok.com", "vimeo.com")):
                    if not p_clean.startswith(("http://", "https://")):
                        p_clean = "https://" + p_clean.lstrip("/")
                    urls.append(p_clean)

        if not urls:
            self.log(f"⚠️ Žádné platné URL ke stažení: {raw[:60]}")
            if text is None:
                self.entry_url.clear()
            return

        added_urls = []
        is_running = self.worker is not None and self.worker.isRunning()
        for u in urls:
            entry = f"YT:{u}"
            if entry not in self.file_list:
                self.file_list.append(entry)
                added_urls.append(u)
                if is_running:
                    self.worker.add_item(entry)

        if added_urls:
            suffix = "do běžící fronty" if is_running else "do fronty"
            self.log(f"➕ Přidáno {len(added_urls)} URL {suffix} (celkem ve frontě: {len(self.file_list)})")
            self.update_file_display()
            self._update_quality_btn_state()
            if not is_running or self._current_processing_item is None:
                self._start_info_fetch(added_urls[0])

        if text is None:
            self.entry_url.clear()

    def _start_info_fetch(self, url: str):
        cached = self._info_cache.get(url)
        if cached is not None:
            self._on_info_ready(cached, url)
            return
        if self._active_fetch is not None and self._active_fetch.isRunning():
            self._active_fetch.cancel()
        self.thumb_img_label.setText("⏳")
        self.thumb_title_label.setText("Načítám info o videu...")
        t = InfoFetchThread(url, cookies_browser=self.combo_cookies.currentText())
        self._running_fetches.add(t)
        t.finished.connect(lambda th=t: self._running_fetches.discard(th))
        t.info_ready.connect(lambda info, u=url: self._on_info_ready(info, u))
        t.info_error.connect(self._on_info_error)
        t.yt_client_succeeded.connect(self._on_yt_client_succeeded)
        self._active_fetch = t
        t.start()

    def _on_info_ready(self, info: dict, raw_url: str = ""):
        if raw_url:
            self._info_cache[raw_url] = info
        title = info.get("title", "—")
        channel = info.get("uploader") or info.get("channel") or "—"
        duration = info.get("duration") or 0
        dur_str = f"{int(duration) // 60}:{int(duration) % 60:02d}" if duration else "—"
        self.thumb_title_label.setText(title[:80])
        self.thumb_meta_label.setText(f"{channel} · {dur_str}")
        self.thumb_meta_label.setVisible(True)
        thumb_url = info.get("thumbnail") or ""
        if thumb_url:
            if self._pending_thumb_reply is not None:
                try:
                    self._pending_thumb_reply.abort()
                except Exception:
                    pass
                self._pending_thumb_reply = None
            req = QNetworkRequest(QUrl(thumb_url))
            rep = self._nam.get(req)
            self._pending_thumb_reply = rep
            rep.finished.connect(lambda r=rep: self._on_thumb_loaded(r))
        self._update_quality_btn_state()
        self.update_file_display()

    def _on_thumb_loaded(self, reply: QNetworkReply):
        try:
            if reply.error() == QNetworkReply.NetworkError.NoError:
                px = QPixmap()
                if px.loadFromData(reply.readAll()) and not px.isNull():
                    scaled = px.scaled(
                        480,
                        270,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    self.thumb_img_label.setPixmap(scaled)
                    self.thumb_img_label.setText("")
        except Exception:
            pass
        finally:
            reply.deleteLater()
            if self._pending_thumb_reply is reply:
                self._pending_thumb_reply = None

    def _on_info_error(self, err: str):
        self.thumb_img_label.setText("⚠️")
        self.thumb_title_label.setText("Nelze načíst info")
        self.thumb_meta_label.setText(err[:80])
        self.thumb_meta_label.setVisible(bool(err))

    def _update_quality_btn_state(self):
        has_url = any(f.startswith("YT:") for f in self.file_list)
        self.btn_quality.setEnabled(has_url)

    def _on_queue_selection_changed(self):
        removable = [
            it.data(Qt.ItemDataRole.UserRole)
            for it in self.file_list_widget.selectedItems()
            if it.data(Qt.ItemDataRole.UserRole)
            and it.data(Qt.ItemDataRole.UserRole) != self._current_processing_item
        ]
        self.btn_remove_selected.setEnabled(bool(removable))

    def remove_selected_items(self, *args, **kwargs):
        selected = [
            it.data(Qt.ItemDataRole.UserRole)
            for it in self.file_list_widget.selectedItems()
            if it.data(Qt.ItemDataRole.UserRole)
        ]
        if not selected:
            return
        removed = 0
        is_running = self.worker is not None and self.worker.isRunning()
        for entry in selected:
            if entry == self._current_processing_item:
                self.log("ℹ️ Právě zpracovávanou položku nelze odebrat (použij tlačítko STOP).")
                continue
            if entry in self.file_list:
                self.file_list.remove(entry)
                removed += 1
            if entry.startswith("YT:"):
                self._url_formats.pop(entry[3:], None)
            if is_running and self.worker is not None:
                self.worker.remove_item(entry)
        if removed:
            self.log(f"✕ Odebráno z fronty: {removed} položek.")
            self.update_file_display()
            self._update_quality_btn_state()

    def _open_quality_dialog(self, *args, **kwargs):
        url_items = [f[3:] for f in self.file_list if f.startswith("YT:")]
        if not url_items:
            return
        dlg = BatchQualityDialog(
            url_list=url_items,
            info_cache=self._info_cache,
            url_formats=self._url_formats,
            output_dir=self.entry_output.text(),
            parent=self,
            cookies_browser=self.combo_cookies.currentText(),
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._url_formats.update(dlg.result_formats)
            if dlg.result_output and dlg.result_output != self.entry_output.text():
                self.entry_output.setText(dlg.result_output)
                self.output_folder = Path(dlg.result_output)
            # Pokud stahování už běží, nespouštěj druhé vlákno — jen aktualizuj formáty v běžícím workeru!
            if self.worker is not None and self.worker.isRunning():
                self.worker.set_url_formats(dlg.result_formats)
                self.log("🎬 Zvolená kvalita byla uložena pro zbývající položky v běžící frontě.")
            else:
                self.start_transcribe()

    def clear_files(self, *args, **kwargs):
        if self.worker is not None and self.worker.isRunning():
            with self.worker._lock:
                self.worker.queue.clear()
            self.log("🗑️ Fronta stahování byla vyprázdněna.")
        self.file_list.clear()
        self._url_formats.clear()
        self._current_processing_item = None
        self.update_file_display()
        self._update_quality_btn_state()
        self.thumb_img_label.setText("🎬")
        self.thumb_img_label.setPixmap(QPixmap())
        self.thumb_title_label.setText("Zadej URL nebo přetáhni média...")
        self.thumb_meta_label.setText("")
        self.thumb_meta_label.setVisible(False)

    def _format_entry_label(self, entry: str) -> str:
        if entry.startswith("YT:"):
            u = entry[3:]
            cached_title = self._info_cache.get(u, {}).get("title")
            return f"🎬 {cached_title[:68]}" if cached_title else f"🔗 {u[:68]}"
        return f"📄 {Path(entry).name}"

    def update_file_display(self):
        c = themes.get_colors()
        self.file_list_widget.blockSignals(True)
        try:
            self.file_list_widget.clear()
            curr = self._current_processing_item
            if curr:
                item = QListWidgetItem(f"▶ [ZPRACOVÁVÁM] {self._format_entry_label(curr)}")
                item.setData(Qt.ItemDataRole.UserRole, curr)
                item.setForeground(QColor(c["accent"]))
                item.setToolTip(curr[3:] if curr.startswith("YT:") else curr)
                self.file_list_widget.addItem(item)

            idx = 1
            for f in self.file_list:
                if f == curr:
                    continue
                item = QListWidgetItem(f"{idx}. {self._format_entry_label(f)}")
                item.setData(Qt.ItemDataRole.UserRole, f)
                item.setToolTip(f[3:] if f.startswith("YT:") else f)
                self.file_list_widget.addItem(item)
                idx += 1

            if self.file_list_widget.count() == 0:
                ph = QListWidgetItem("Žádné soubory ani odkazy ve frontě (můžeš je sem i přetáhnout myší)…")
                ph.setFlags(Qt.ItemFlag.NoItemFlags)
                ph.setForeground(QColor(c["text_dim"]))
                self.file_list_widget.addItem(ph)
        finally:
            self.file_list_widget.blockSignals(False)

        tot = len(self.file_list) + (1 if curr and curr not in self.file_list else 0)
        self.lbl_count.setText(f"{tot} ve frontě")
        self._on_queue_selection_changed()

    def browse_output(self, *args, **kwargs):
        folder = QFileDialog.getExistingDirectory(self, "Výstupní složka", str(self.output_folder))
        if folder:
            new_folder = Path(folder)
            if new_folder.resolve() != self.output_folder.resolve():
                self.config["gallery_cleared_at"] = 0.0
                self.gallery.set_cleared_after(0.0)
            self.output_folder = new_folder
            self.entry_output.setText(folder)
            self.save_settings()
            self.gallery.set_folder(self.output_folder)

    def _open_output_folder(self):
        folder = self.entry_output.text().strip() or str(self.output_folder)
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
            open_path_in_file_manager(folder)
        except OSError as e:
            self.log(f"⚠️ Nelze otevřít výstupní složku '{folder}': {e}")
            QMessageBox.warning(self, "Výstupní složka", f"Složku nelze vytvořit ani otevřít:\n{folder}\n\n{e}")

    def start_transcribe(self, *args, **kwargs):
        if self.worker is not None and self.worker.isRunning():
            self.log("ℹ️ Zpracování už běží — nové položky se zpracují automaticky v aktuální frontě.")
            return
        if not self.file_list:
            QMessageBox.warning(self, "Upozornění", "Nejdříve přidej soubory nebo URL!")
            return
        typed = self.entry_output.text().strip()
        if typed:
            try:
                Path(typed).mkdir(parents=True, exist_ok=True)
                if Path(typed).resolve() != Path(self.output_folder).resolve():
                    # Ručně přepsaná výstupní složka: galerie "Dřív stažené" musí sledovat tu novou
                    self.gallery.set_cleared_after(0.0)
                    self.config["gallery_cleared_at"] = 0.0
                    self.output_folder = Path(typed)
                    self.gallery.set_folder(self.output_folder)
                self.output_folder = Path(typed)
            except OSError as e:
                self.log(f"⚠️ Neplatná výstupní složka '{typed}' ({e}), používám {self.output_folder}")
                self.entry_output.setText(str(self.output_folder))
        self.save_settings()
        options = {
            "model": self.combo_model.currentText(),
            "language": self.combo_lang.currentText(),
            "export_txt": self.chk_txt.isChecked(),
            "export_srt": self.chk_srt.isChecked(),
            "export_vtt": self.chk_vtt.isChecked(),
            "export_json": self.chk_json.isChecked(),
            "yt_download_video": self.chk_video.isChecked(),
            "yt_download_audio": self.chk_mp3.isChecked(),
            # Zaškrtnuto → vynutí celý playlist; nezaškrtnuto → None (čisté profily/playlisty fungují automaticky, watch?v=...&list=... stáhne 1 video)
            "allow_playlist": True if self.chk_playlist.isChecked() else None,
            "cookies_browser": self.combo_cookies.currentText(),
        }
        self.btn_start.setEnabled(False)
        self.btn_start.setText("⏳...")
        self.logo.set_pulsing(True)
        self.worker = TranscribeWorker(
            self.file_list.copy(),
            options,
            str(self.output_folder),
            url_formats=dict(self._url_formats),
        )
        self.worker.log_signal.connect(self.log)
        self.worker.finished_signal.connect(self.on_finished)
        self.worker.progress_signal.connect(self._on_dl_progress)
        self.worker.media_signal.connect(self._on_media_ready)
        self.worker.item_started_signal.connect(self._on_item_started)
        self.worker.item_finished_signal.connect(self._on_item_finished)
        self.worker.yt_client_succeeded.connect(self._on_yt_client_succeeded)
        self.worker.start()

    def _on_item_started(self, filepath: str, curr_idx: int, total_count: int):
        self._current_processing_item = filepath
        if filepath.startswith("YT:"):
            self._start_info_fetch(filepath[3:])
        self.update_file_display()

    def _on_item_finished(self, filepath: str, success: bool):
        if filepath in self.file_list:
            self.file_list.remove(filepath)
        if self._current_processing_item == filepath:
            self._current_processing_item = None
        self.update_file_display()
        self._update_quality_btn_state()

    def _on_media_ready(self, path: str, title: str):
        try:
            self.player.add_media(path, title, select=False)
        except Exception:
            pass
        try:
            self._refresh_gallery_timer.start(1200)
        except Exception:
            pass

    def _on_gallery_play(self, path: str, title: str):
        try:
            self.player.add_media(path, title)
            self.player.play()
        except Exception:
            pass

    def _on_gallery_clear_player(self):
        try:
            self.player.stop()
            self.player.clear()
        except Exception:
            pass
        # Pokud zrovna neběží stahování, pročisti i náhled a titulek v okně přehrávače
        is_downloading = bool(self._current_processing_item or (self.worker and self.worker.isRunning()))
        if not is_downloading:
            self.thumb_img_label.setText("🎬")
            self.thumb_img_label.setPixmap(QPixmap())
            self.thumb_title_label.setText("Zadej URL nebo přetáhni média...")
            self.thumb_meta_label.setText("")
            self.thumb_meta_label.setVisible(False)

    def _on_gallery_history_cleared(self, cleared_at: float):
        self.config["gallery_cleared_at"] = float(cleared_at)
        save_config(self.config)

    def _offer_to_player(self, paths):
        for p in paths:
            try:
                if os.path.isfile(p) and os.path.splitext(p)[1].lower() in MEDIA_EXTS:
                    self.player.add_media(p, select=False)
            except Exception:
                pass

    def stop_transcribe(self, *args, **kwargs):
        if self.worker:
            self.worker.stop()
            self.log("⏹ Zastavuji stahování / přepis...")

    def _on_dl_progress(self, pct: float, speed: str, eta: str):
        if pct <= 0.0 and not speed:
            self._dl_progress_bar.setVisible(False)
            self._dl_info_label.setVisible(False)
            self._dl_progress_bar.setRange(0, 1000)
            return
        self._dl_progress_bar.setVisible(True)
        self._dl_info_label.setVisible(True)
        if pct < 0.0:
            self._dl_progress_bar.setRange(0, 0)
            self._dl_info_label.setText(f"⏳ {speed or 'zpracovávám'}…")
            return
        self._dl_progress_bar.setRange(0, 1000)
        self._dl_progress_bar.setValue(int(min(pct, 100.0) * 10))
        if speed.endswith("f/s"):
            self._dl_info_label.setText(f"🎤 {speed} · {pct:.1f}%" + (f" (ETA {eta})" if eta else ""))
        elif speed.endswith("x"):
            self._dl_info_label.setText(f"🎬 převod {pct:.1f}% • {speed}" + (f" (ETA {eta})" if eta else ""))
        elif speed:
            self._dl_info_label.setText(f"⬇ {pct:.1f}% • {speed}")

    def on_finished(self, count: int, duration: float):
        self.logo.set_pulsing(False)
        self.btn_start.setEnabled(True)
        self.btn_start.setText("⭐ Nejlepší (auto)")
        self._current_processing_item = None
        if not self.file_list:
            self.thumb_title_label.setText("Všechny položky dokončeny!")
            self.thumb_meta_label.setText("")
            self.thumb_meta_label.setVisible(False)
        else:
            self.log(f"ℹ️ Ve frontě zůstalo {len(self.file_list)} nedokončených položek.")
        self.update_file_display()
        self._dl_progress_bar.setVisible(False)
        self._dl_info_label.setVisible(False)

    def save_settings(self):
        self.config["theme"] = themes.CURRENT_THEME
        self.config["model"] = self.combo_model.currentText()
        self.config["language"] = self.combo_lang.currentText()
        self.config["cookies_browser"] = self.combo_cookies.currentText()
        self.config["output_dir"] = str(self.output_folder)
        self.config["export_txt"] = self.chk_txt.isChecked()
        self.config["export_srt"] = self.chk_srt.isChecked()
        self.config["export_vtt"] = self.chk_vtt.isChecked()
        self.config["export_json"] = self.chk_json.isChecked()
        self.config["yt_download_video"] = self.chk_video.isChecked()
        self.config["yt_download_audio"] = self.chk_mp3.isChecked()
        self.config["yt_download_playlist"] = self.chk_playlist.isChecked()
        try:
            self.config["player_volume"] = self.player.volume()
            self.config["player_speed"] = self.player.speed()
        except Exception:
            pass
        save_config(self.config)

    def cycle_theme(self):
        c = themes.get_colors()
        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{ background: rgba(12, 12, 18, 240); border: 1px solid {c['accent']}; border-radius: 8px; padding: 4px; color: {c['text']}; }}
            QMenu::item:selected {{ background: {c['accent']}; color: black; }}
        """)
        for name, th in themes.THEMES.items():
            px = QPixmap(16, 16)
            px.fill(QColor(th["bg"]))
            p = QPainter(px)
            p.setBrush(QBrush(QColor(th["accent"])))
            p.setPen(QColor(th["accent"]))
            p.drawRoundedRect(2, 2, 12, 12, 3, 3)
            p.end()
            act = menu.addAction(QIcon(px), f"  {name}")
            act.setCheckable(True)
            act.setChecked(name == themes.CURRENT_THEME)
            act.triggered.connect(lambda _ch=False, n=name: self.apply_theme_by_name(n))
        menu.exec(self.logo_container.mapToGlobal(self.logo_container.rect().bottomLeft()))

    def apply_theme_by_name(self, name: str):
        if name not in themes.THEMES:
            return
        c = themes.set_current_theme(name)
        themes.apply_global_tooltip_style(c)
        self.setStyleSheet(themes.build_stylesheet(c))
        self._apply_inline_theme_styles(c)
        self.config["theme"] = name
        save_config(self.config)
        self.update_file_display()
        self.update()

    def shutdown_background_tasks(self):
        try:
            self._init_gallery_timer.stop()
            self._refresh_gallery_timer.stop()
        except Exception:
            pass
        self.save_settings()
        try:
            self.player.stop()
        except Exception:
            pass
        try:
            self.gallery.shutdown()
        except Exception:
            pass
        if self._pending_thumb_reply is not None:
            try:
                self._pending_thumb_reply.abort()
            except Exception:
                pass
            self._pending_thumb_reply = None
        for t in list(self._running_fetches):
            try:
                t.cancel()
                if t.isRunning():
                    t.wait(1500)
            except Exception:
                pass
        self._running_fetches.clear()
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(2500)
        if self._updater is not None and self._updater.isRunning():
            if not self._updater.wait(3000):
                self._updater.terminate()
                self._updater.wait(1000)


class WhisperMainWindow(QMainWindow):
    def __init__(self, enable_auto_update: bool = True):
        super().__init__()
        self.setWindowTitle(f"🌸 {APP_NAME} — Přepisovač & Stahovač")
        self.setWindowIcon(themes.load_app_icon(get_assets_dir()))
        self.setMinimumSize(1060, 760)
        self.resize(1120, 820)
        self.widget = WhisperWidget(self, enable_auto_update=enable_auto_update)
        self.setCentralWidget(self.widget)

    def closeEvent(self, event):
        self.widget.shutdown_background_tasks()
        event.accept()
