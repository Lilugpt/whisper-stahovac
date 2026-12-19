# -*- coding: utf-8 -*-
"""
Tabulkový dialog výběru kvality videa a audia (BatchQualityDialog) s barevnými badge.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import themes
from .downloader import InfoFetchThread


def _kw_fmt_size(b) -> str:
    if not b:
        return "? MB"
    if b >= 1_073_741_824:
        return f"{b / 1_073_741_824:.2f} GB"
    if b >= 1_048_576:
        return f"{b / 1_048_576:.0f} MB"
    if b >= 1024:
        return f"{b / 1024:.0f} KB"
    return f"{b} B"


def _kw_fmt_res(f: dict) -> str:
    w = f.get("width")
    h = f.get("height")
    note = f.get("format_note") or ""
    fps = f.get("fps")
    fps_s = f" ({int(fps)}fps)" if fps else ""
    if w and h:
        return f"{w}x{h}{fps_s}"
    if note:
        return note
    return "—"


def _kw_size_color(b) -> str:
    if not b:
        return "#888888"
    if b >= 2_147_483_648:
        return "#4caf50"
    if b >= 524_288_000:
        return "#8bc34a"
    if b >= 104_857_600:
        return "#cddc39"
    if b >= 10_485_760:
        return "#ffc107"
    return "#aaaaaa"


def _kw_quality_badge(f: dict, is_best: bool) -> tuple:
    if is_best:
        return "⭐ NEJLEPŠÍ", "#e91e63"
    note = (f.get("format_note") or "").lower()
    h = f.get("height") or 0
    dyn = (f.get("dynamic_range") or "").lower()
    if "hdr" in note or "dolby" in note or "hdr" in dyn:
        return "HDR", "#9c27b0"
    if h >= 2160:
        return "4K", "#f44336"
    if h >= 1440:
        return "2K", "#ff5722"
    if h >= 1080:
        return "FHD", "#2196f3"
    if h >= 720:
        return "HD", "#4caf50"
    return "", ""


class BatchQualityDialog(QDialog):
    _AUTO_FMT = (
        "bestvideo[ext=webm]+bestaudio[ext=webm]/"
        "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
    )

    def __init__(self, url_list, info_cache, url_formats, output_dir, parent=None, cookies_browser: str = "Žádné"):
        super().__init__(parent)
        self.url_list = url_list
        self.info_cache = info_cache
        self.url_formats = url_formats
        self.output_dir = output_dir
        self.cookies_browser = cookies_browser
        self.result_formats = {}
        self.result_output = output_dir

        self._current_url = url_list[0] if url_list else ""
        self._sel_video_fid = None
        self._sel_audio_fid = None
        self._best_fid = None
        self._row_frames = []
        self._video_fmts = []
        self._audio_fmts = []
        self._fetch_threads = []

        self.setWindowTitle("Vybrat zdrojový formát — Whisper Stahovač")
        self.resize(980, 680)
        self.setMinimumSize(820, 500)
        self.setModal(True)
        self._build_ui()
        self._init_load()

    def _build_ui(self):
        self.setStyleSheet(themes.build_tooltip_stylesheet())
        root = QVBoxLayout(self)
        root.setSpacing(0)
        root.setContentsMargins(0, 0, 0, 0)

        top_bar = QFrame()
        top_bar.setStyleSheet("background: #0d1b2a; border-bottom: 1px solid #1e3a5f;")
        top_bar.setFixedHeight(50)
        top_h = QHBoxLayout(top_bar)
        top_h.setContentsMargins(16, 8, 16, 8)

        self.lbl_title = QLabel("Vybrat zdrojový formát")
        self.lbl_title.setStyleSheet("color: #e0e8f0; font-size: 14px; font-weight: bold; background: transparent;")
        top_h.addWidget(self.lbl_title)
        top_h.addStretch()

        self.video_combo = QComboBox()
        self.video_combo.setMinimumWidth(300)
        self.video_combo.setFixedHeight(32)
        self.video_combo.setStyleSheet(
            "QComboBox { background: #1e3a5f; color: #c0d8f0; "
            "border: 1px solid #2a5080; border-radius: 4px; padding: 4px 8px; }"
            "QComboBox::drop-down { border: none; }"
            "QComboBox QAbstractItemView { background: #142233; color: #e2e8f0; selection-background-color: #1976d2; selection-color: white; }"
        )
        for url in self.url_list:
            info = self.info_cache.get(url)
            label = info.get("title", url[:50]) if info else url[:50]
            self.video_combo.addItem(label[:70], url)
        self.video_combo.currentIndexChanged.connect(self._on_video_changed)
        self.video_combo.setVisible(len(self.url_list) > 1)
        top_h.addWidget(self.video_combo)
        root.addWidget(top_bar)

        hdr = QFrame()
        hdr.setStyleSheet("background: #1565c0; border: none;")
        hdr.setFixedHeight(32)
        hdr_h = QHBoxLayout(hdr)
        hdr_h.setContentsMargins(8, 4, 8, 4)
        hdr_h.setSpacing(0)

        def _hdr_lbl(text, width=None, align="left"):
            lbl = QLabel(text)
            lbl.setStyleSheet("color: #bbdefb; font-size: 10px; font-weight: bold; background: transparent;")
            if width:
                lbl.setFixedWidth(width)
            if align == "right":
                lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            else:
                lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            return lbl

        hdr_h.addWidget(_hdr_lbl("", 34))
        hdr_h.addWidget(_hdr_lbl("Kvalita", 90))
        hdr_h.addWidget(_hdr_lbl("Název  /  Formát  /  Rozlišení"), 1)
        hdr_h.addWidget(_hdr_lbl("Bitrate", 80, "right"))
        hdr_h.addWidget(_hdr_lbl("Velikost ↓", 115, "right"))
        root.addWidget(hdr)

        self._scroll_area = QScrollArea()
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setStyleSheet(
            "QScrollArea { border: none; background: #121212; }"
            "QScrollBar:vertical { background: #1e1e2e; width: 8px; border-radius: 4px; }"
            "QScrollBar::handle:vertical { background: #3a3a5a; border-radius: 4px; }"
        )
        self._list_widget = QWidget()
        self._list_widget.setStyleSheet("background: #121212;")
        self._list_vbox = QVBoxLayout(self._list_widget)
        self._list_vbox.setSpacing(2)
        self._list_vbox.setContentsMargins(8, 8, 8, 8)
        self._list_vbox.addStretch()
        self._scroll_area.setWidget(self._list_widget)
        root.addWidget(self._scroll_area, 1)

        bot = QFrame()
        bot.setStyleSheet("background: #1a1a2a; border-top: 1px solid #2a2a4a;")
        bot.setFixedHeight(100)
        bot_v = QVBoxLayout(bot)
        bot_v.setContentsMargins(16, 8, 16, 8)
        bot_v.setSpacing(6)

        audio_row = QHBoxLayout()
        self.chk_audio = QCheckBox("Audio:")
        self.chk_audio.setChecked(True)
        self.chk_audio.setStyleSheet("color: #c0d0e0; background: transparent;")
        audio_row.addWidget(self.chk_audio)

        self.combo_audio = QComboBox()
        self.combo_audio.setMinimumWidth(280)
        self.combo_audio.setFixedHeight(28)
        self.combo_audio.setStyleSheet(
            "QComboBox { background: #1e2e3e; color: #c0d8f0; border: 1px solid #2a5080; border-radius: 4px; padding: 2px 6px; }"
            "QComboBox QAbstractItemView { background: #142233; color: #e2e8f0; selection-background-color: #1976d2; selection-color: white; }"
        )
        self.combo_audio.currentIndexChanged.connect(self._on_audio_changed)
        audio_row.addWidget(self.combo_audio)
        audio_row.addStretch()
        bot_v.addLayout(audio_row)

        ctrl_row = QHBoxLayout()
        folder_lbl = QLabel("📁 Uložit do:")
        folder_lbl.setStyleSheet("color: #a0b0c0; background: transparent;")
        ctrl_row.addWidget(folder_lbl)

        self.entry_output = QLineEdit(self.output_dir)
        self.entry_output.setFixedHeight(32)
        self.entry_output.setStyleSheet(
            "QLineEdit { background: #1e2e3e; color: #c0d8f0; border: 1px solid #2a5080; border-radius: 4px; padding: 4px 8px; }"
        )
        ctrl_row.addWidget(self.entry_output, 1)

        btn_browse = QPushButton("📁")
        btn_browse.setFixedSize(34, 32)
        btn_browse.clicked.connect(self._browse_output)
        ctrl_row.addWidget(btn_browse)

        ctrl_row.addSpacing(16)

        self.btn_ok = QPushButton("STAHOVAT")
        self.btn_ok.setFixedHeight(38)
        self.btn_ok.setMinimumWidth(120)
        self.btn_ok.setStyleSheet(
            "QPushButton { background: #e91e63; color: white; font-size: 13px; font-weight: bold; border-radius: 4px; border: none; }"
            "QPushButton:hover { background: #c2185b; }"
            "QPushButton:disabled { background: #555; color: #999; }"
        )
        self.btn_ok.clicked.connect(self._confirm)
        ctrl_row.addWidget(self.btn_ok)

        btn_cancel = QPushButton("ZRUŠIT")
        btn_cancel.setFixedHeight(38)
        btn_cancel.setMinimumWidth(90)
        btn_cancel.setStyleSheet(
            "QPushButton { background: transparent; color: #a0b0c0; border: 1px solid #555; border-radius: 4px; }"
            "QPushButton:hover { background: #2a1a1a; color: #ff6060; border-color: #ff4040; }"
        )
        btn_cancel.clicked.connect(self.reject)
        ctrl_row.addWidget(btn_cancel)

        bot_v.addLayout(ctrl_row)
        root.addWidget(bot)

    def closeEvent(self, event):
        self._cancel_threads()
        super().closeEvent(event)

    def reject(self):
        self._cancel_threads()
        super().reject()

    def _cancel_threads(self):
        for t in self._fetch_threads:
            try:
                t.cancel()
                if t.isRunning():
                    t.wait(1000)
            except Exception:
                pass
        self._fetch_threads.clear()

    def _init_load(self):
        if not self.url_list:
            return
        url = self._current_url
        info = self.info_cache.get(url)
        if info:
            self._load_formats_for_url(url, info)
        else:
            self._show_loading()
            t = InfoFetchThread(url, cookies_browser=self.cookies_browser)
            t.info_ready.connect(lambda i, u=url: self._on_fetch_ready(u, i))
            t.info_error.connect(lambda e, u=url: self._on_fetch_error(u, e))
            self._fetch_threads.append(t)
            t.start()

    def _on_video_changed(self, idx: int):
        self._stash_current_selection()
        url = self.video_combo.itemData(idx)
        if url:
            self._current_url = url
            info = self.info_cache.get(url)
            if info:
                self._load_formats_for_url(url, info)
            else:
                self._show_loading()
                t = InfoFetchThread(url, cookies_browser=self.cookies_browser)
                t.info_ready.connect(lambda i, u=url: self._on_fetch_ready(u, i))
                t.info_error.connect(lambda e, u=url: self._on_fetch_error(u, e))
                self._fetch_threads.append(t)
                t.start()

    def _on_fetch_ready(self, url: str, info: dict):
        self.info_cache[url] = info
        for i in range(self.video_combo.count()):
            if self.video_combo.itemData(i) == url:
                title = info.get("title", url[:50])[:70]
                self.video_combo.setItemText(i, title)
                break
        if url == self._current_url:
            self._load_formats_for_url(url, info)

    def _on_fetch_error(self, url: str, err: str):
        if url == self._current_url:
            self._clear_rows()
            lbl = QLabel(f"⚠️ Nelze načíst formáty: {err[:80]}")
            lbl.setStyleSheet("color: #ff6060; padding: 20px; background: transparent;")
            self._list_vbox.insertWidget(self._list_vbox.count() - 1, lbl)
            self.btn_ok.setEnabled(False)

    def _show_loading(self):
        self._clear_rows()
        lbl = QLabel("⏳ Načítám dostupné formáty...")
        lbl.setStyleSheet("color: #8899aa; padding: 20px; font-size: 13px; background: transparent;")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._list_vbox.insertWidget(self._list_vbox.count() - 1, lbl)
        self.btn_ok.setEnabled(False)

    def _load_formats_for_url(self, url: str, info: dict):
        self._clear_rows()
        self._sel_video_fid = None
        self._sel_audio_fid = None

        title = info.get("title", "")
        if title:
            self.lbl_title.setText(title[:70])

        all_fmts = info.get("formats", [])
        self._video_fmts = [
            f for f in all_fmts
            if f.get("vcodec", "none") not in ("none", None, "") and f.get("height")
        ]
        self._video_fmts.sort(
            key=lambda f: (
                f.get("height") or 0,
                f.get("tbr") or f.get("vbr") or 0,
                f.get("filesize") or f.get("filesize_approx") or 0,
            ),
            reverse=True,
        )

        self._audio_fmts = [
            f for f in all_fmts
            if f.get("acodec", "none") not in ("none", None, "")
            and f.get("vcodec", "none") in ("none", None, "")
        ]

        self._best_fid = self._video_fmts[0].get("format_id") if self._video_fmts else None
        self._row_frames = []
        for idx, fmt in enumerate(self._video_fmts):
            is_best = fmt.get("format_id") == self._best_fid
            row = self._add_format_row(idx, fmt, is_best, title)
            self._row_frames.append(row)

        saved = self.url_formats.get(url)
        pre_select = None
        if saved:
            saved_vid = saved.split("+", 1)[0].split("/", 1)[0]
            for idx, fmt in enumerate(self._video_fmts):
                fid = fmt.get("format_id", "")
                if fid and fid == saved_vid:
                    pre_select = (idx, fid)
                    break
        if pre_select is None and self._best_fid:
            pre_select = (0, self._best_fid)

        if pre_select is not None:
            self._select_row(pre_select[0], pre_select[1])

        self._populate_audio_combo(self._audio_fmts)
        self.btn_ok.setEnabled(True)

    def _clear_rows(self):
        self._row_frames = []
        while self._list_vbox.count() > 1:
            item = self._list_vbox.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _add_format_row(self, idx: int, fmt: dict, is_best: bool, video_title: str) -> QFrame:
        fid = fmt.get("format_id", "?")
        ext = (fmt.get("ext") or "").upper()
        res = _kw_fmt_res(fmt)
        fps = fmt.get("fps")
        fps_s = f" • {int(fps)}fps" if fps else ""
        vcodec = (fmt.get("vcodec") or "").split(".")[0]
        tbr = fmt.get("tbr") or fmt.get("vbr") or 0
        tbr_s = f"{int(tbr)} kbps" if tbr else "—"
        sz_raw = fmt.get("filesize") or fmt.get("filesize_approx")
        sz_s = _kw_fmt_size(sz_raw)
        sz_col = _kw_size_color(sz_raw)
        dyn = (fmt.get("dynamic_range") or "").upper()
        hdr_tag = f" [{dyn}]" if dyn and dyn not in ("SDR", "") else ""
        badge_txt, badge_col = _kw_quality_badge(fmt, is_best)

        row = QFrame()
        row.setObjectName("formatRow")
        row.setFixedHeight(54)
        if is_best:
            row.setStyleSheet("QFrame#formatRow { background: #1a1400; border: 2px solid #e91e63; border-radius: 4px; margin: 1px; }")
        else:
            row.setStyleSheet("QFrame#formatRow { background: #1e1e2e; border: 1px solid transparent; border-radius: 4px; margin: 1px; }")

        h = QHBoxLayout(row)
        h.setContentsMargins(6, 4, 6, 4)
        h.setSpacing(6)

        play_lbl = QLabel("▶")
        play_lbl.setFixedWidth(20)
        play_lbl.setStyleSheet("color: #e91e63; font-size: 12px; background: transparent;")
        play_lbl.setVisible(is_best)
        row._play_lbl = play_lbl  # type: ignore[attr-defined]
        h.addWidget(play_lbl)

        badge_frame = QFrame()
        badge_frame.setFixedWidth(90)
        badge_frame.setFixedHeight(28)
        badge_layout = QHBoxLayout(badge_frame)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        if badge_txt:
            badge_lbl = QLabel(badge_txt)
            badge_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge_lbl.setStyleSheet(
                f"background: {badge_col}; color: white; font-size: 10px; font-weight: bold; border-radius: 4px; padding: 2px 6px;"
            )
            badge_layout.addWidget(badge_lbl)
        else:
            badge_layout.addStretch()
        badge_frame.setStyleSheet("background: transparent;")
        h.addWidget(badge_frame)

        info_v = QVBoxLayout()
        info_v.setSpacing(1)
        title_lbl = QLabel((video_title or fid)[:70])
        title_lbl.setStyleSheet("color: #dde8f0; font-size: 11px; font-weight: bold; background: transparent;")
        info_v.addWidget(title_lbl)

        detail = f"  {fid}  •  {ext}  •  {res}{hdr_tag}{fps_s}  •  [{vcodec}]"
        detail_lbl = QLabel(detail)
        detail_lbl.setStyleSheet(
            "color: #6a8a9a; font-size: 10px; font-family: 'Consolas', 'DejaVu Sans Mono', monospace; background: transparent;"
        )
        info_v.addWidget(detail_lbl)
        h.addLayout(info_v, 1)

        tbr_lbl = QLabel(tbr_s)
        tbr_lbl.setFixedWidth(80)
        tbr_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        tbr_lbl.setStyleSheet("color: #778899; font-size: 11px; background: transparent;")
        h.addWidget(tbr_lbl)

        sz_lbl = QLabel(sz_s)
        sz_lbl.setFixedWidth(115)
        sz_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        sz_lbl.setStyleSheet(f"color: {sz_col}; font-size: 13px; font-weight: bold; background: transparent;")
        h.addWidget(sz_lbl)

        row.mousePressEvent = lambda _e, i=idx, f=fid: self._select_row(i, f)
        for child in row.findChildren(QLabel):
            child.mousePressEvent = lambda _e, i=idx, f=fid: self._select_row(i, f)

        count = self._list_vbox.count()
        self._list_vbox.insertWidget(count - 1, row)
        return row

    def _select_row(self, idx: int, fid: str):
        self._sel_video_fid = fid
        for i, (row, fmt) in enumerate(zip(self._row_frames, self._video_fmts)):
            fmt_fid = fmt.get("format_id", "")
            is_best = fmt_fid == self._best_fid
            selected = i == idx
            if selected:
                row.setStyleSheet("QFrame#formatRow { background: #1a3555; border: 2px solid #1976d2; border-radius: 4px; margin: 1px; }")
            elif is_best:
                row.setStyleSheet("QFrame#formatRow { background: #1a1400; border: 2px solid #e91e63; border-radius: 4px; margin: 1px; }")
            else:
                row.setStyleSheet("QFrame#formatRow { background: #1e1e2e; border: 1px solid transparent; border-radius: 4px; margin: 1px; }")
            if hasattr(row, "_play_lbl"):
                row._play_lbl.setVisible(selected)

    def _on_audio_changed(self, idx: int):
        self._sel_audio_fid = self.combo_audio.itemData(idx)

    def _populate_audio_combo(self, audio_fmts: list):
        self.combo_audio.blockSignals(True)
        try:
            self.combo_audio.clear()
            if not audio_fmts:
                self.combo_audio.addItem("Automaticky (bestaudio)", "bestaudio")
                self._sel_audio_fid = "bestaudio"
                return
            audio_sorted = sorted(audio_fmts, key=lambda f: f.get("abr") or f.get("tbr") or 0, reverse=True)
            for af in audio_sorted:
                fid = af.get("format_id", "?")
                abr = af.get("abr") or af.get("tbr") or 0
                note = (af.get("format_note") or af.get("ext") or "").upper()
                self.combo_audio.addItem(f"{fid} – {note} ({int(abr)} kbps)", fid)
            if self.combo_audio.count() > 0:
                self.combo_audio.setCurrentIndex(0)
                self._sel_audio_fid = self.combo_audio.itemData(0)
        finally:
            self.combo_audio.blockSignals(False)

    def _browse_output(self):
        folder = QFileDialog.getExistingDirectory(self, "Výstupní složka", self.entry_output.text())
        if folder:
            self.entry_output.setText(folder)

    def _compose_format_string(self) -> str:
        video_fid = self._sel_video_fid or self._best_fid
        if not video_fid:
            return self._AUTO_FMT
        if self.chk_audio.isChecked() and self._sel_audio_fid:
            return f"{video_fid}+{self._sel_audio_fid}/best"
        return f"{video_fid}/best"

    def _stash_current_selection(self):
        if self._current_url and self._sel_video_fid:
            self.result_formats[self._current_url] = self._compose_format_string()

    def _confirm(self):
        self._cancel_threads()
        if self._current_url:
            self.result_formats[self._current_url] = self._compose_format_string()
        for u in self.url_list:
            if u not in self.result_formats:
                self.result_formats[u] = self._AUTO_FMT
        self.result_output = self.entry_output.text()
        self.accept()
