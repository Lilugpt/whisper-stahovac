# -*- coding: utf-8 -*-
"""
Integrovaný multi-přehrávač, prohlížeč médií a galerie dříve stažených videí/skladeb.
Funguje na Linuxu (X11/Wayland) i Windows (včetně spolehlivého fullscreenu,
ostrých vektorových ikon a fallbacku bez QtMultimedia).
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import time
from pathlib import Path
from typing import Dict, Optional

from PyQt6.QtCore import (
    QDir,
    QEvent,
    QPointF,
    QRectF,
    QSize,
    QSortFilterProxyModel,
    Qt,
    QThread,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import QBrush, QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

try:
    from PyQt6.QtGui import QFileSystemModel
except ImportError:
    from PyQt6.QtWidgets import QFileSystemModel  # type: ignore

try:
    from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PyQt6.QtMultimediaWidgets import QVideoWidget
    MULTIMEDIA_AVAILABLE = True
except Exception:
    MULTIMEDIA_AVAILABLE = False

from .paths import (
    MEDIA_EXTS,
    PLAYER_VIDEO_EXTS,
    SUBPROCESS_FLAGS,
    get_ffmpeg_exe,
    open_path_externally,
    open_path_in_file_manager,
)
from . import themes


def _fmt_ms(ms) -> str:
    try:
        s = max(0, int(ms)) // 1000
    except (TypeError, ValueError):
        return "0:00"
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def draw_player_icon(kind: str, color_hex: str, size: int = 16) -> QIcon:
    """Vykreslí ostrou vektorovou ikonu na průhledném pozadí — funguje stejně na Linuxu i Windows
    (na rozdíl od QStyle standardních ikon, které se pod Fusion/Linuxem přebarví na plný čtverec)."""
    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    col = QColor(color_hex)
    pen = QPen(col, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    brush = QBrush(col)

    s = float(size)
    if kind == "play":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brush)
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.28, s * 0.16),
            QPointF(s * 0.84, s * 0.50),
            QPointF(s * 0.28, s * 0.84),
        ]))
    elif kind == "pause":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brush)
        p.drawRoundedRect(QRectF(s * 0.22, s * 0.18, s * 0.20, s * 0.64), 1.2, 1.2)
        p.drawRoundedRect(QRectF(s * 0.58, s * 0.18, s * 0.20, s * 0.64), 1.2, 1.2)
    elif kind == "stop":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brush)
        p.drawRoundedRect(QRectF(s * 0.22, s * 0.22, s * 0.56, s * 0.56), 1.5, 1.5)
    elif kind == "prev":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brush)
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.20, s * 0.14, s * 0.60), 1.0, 1.0)
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.82, s * 0.20),
            QPointF(s * 0.34, s * 0.50),
            QPointF(s * 0.82, s * 0.80),
        ]))
    elif kind == "next":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brush)
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.18, s * 0.20),
            QPointF(s * 0.66, s * 0.50),
            QPointF(s * 0.18, s * 0.80),
        ]))
        p.drawRoundedRect(QRectF(s * 0.70, s * 0.20, s * 0.14, s * 0.60), 1.0, 1.0)
    elif kind == "fullscreen":
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        m, k = s * 0.16, s * 0.38
        # 4 rohy rámce
        p.drawLine(QPointF(m, k), QPointF(m, m))
        p.drawLine(QPointF(m, m), QPointF(k, m))
        p.drawLine(QPointF(s - k, m), QPointF(s - m, m))
        p.drawLine(QPointF(s - m, m), QPointF(s - m, k))
        p.drawLine(QPointF(m, s - k), QPointF(m, s - m))
        p.drawLine(QPointF(m, s - m), QPointF(k, s - m))
        p.drawLine(QPointF(s - k, s - m), QPointF(s - m, s - m))
        p.drawLine(QPointF(s - m, s - m), QPointF(s - m, s - k))
    elif kind == "volume":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brush)
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.12, s * 0.38),
            QPointF(s * 0.32, s * 0.38),
            QPointF(s * 0.54, s * 0.20),
            QPointF(s * 0.54, s * 0.80),
            QPointF(s * 0.32, s * 0.62),
            QPointF(s * 0.12, s * 0.62),
        ]))
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(s * 0.48, s * 0.30, s * 0.24, s * 0.40), -50 * 16, 100 * 16)
        p.drawArc(QRectF(s * 0.56, s * 0.18, s * 0.32, s * 0.64), -50 * 16, 100 * 16)
    elif kind == "mute":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brush)
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.12, s * 0.38),
            QPointF(s * 0.30, s * 0.38),
            QPointF(s * 0.50, s * 0.20),
            QPointF(s * 0.50, s * 0.80),
            QPointF(s * 0.30, s * 0.62),
            QPointF(s * 0.12, s * 0.62),
        ]))
        p.setPen(pen)
        p.drawLine(QPointF(s * 0.62, s * 0.34), QPointF(s * 0.88, s * 0.66))
        p.drawLine(QPointF(s * 0.88, s * 0.34), QPointF(s * 0.62, s * 0.66))
    elif kind == "folder":
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.14, s * 0.24),
            QPointF(s * 0.42, s * 0.24),
            QPointF(s * 0.52, s * 0.34),
            QPointF(s * 0.86, s * 0.34),
            QPointF(s * 0.86, s * 0.78),
            QPointF(s * 0.14, s * 0.78),
        ]))
    elif kind == "clear":
        p.setPen(pen)
        p.drawLine(QPointF(s * 0.24, s * 0.24), QPointF(s * 0.76, s * 0.76))
        p.drawLine(QPointF(s * 0.76, s * 0.24), QPointF(s * 0.24, s * 0.76))

    p.end()
    return QIcon(pix)


if MULTIMEDIA_AVAILABLE:
    class _VideoSurface(QVideoWidget):
        """Video plocha: dvojklik / F = celá obrazovka, Esc = zpět, Mezerník = pauza, ←/→ = skok."""

        toggle_play_requested = pyqtSignal()
        seek_delta_requested = pyqtSignal(int)

        def __init__(self, parent=None):
            super().__init__(parent)
            self._embedded_parent = None
            self._embedded_index = -1
            self._changing_fullscreen = False
            self._fs_enter_guard_until = 0.0
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setWindowTitle("Whisper Stahovač — video (Dvojklik nebo Esc: zpět)")
            self.setToolTip("Dvojklik = celá obrazovka · Esc = zpět · Mezerník = pauza")
            self.fullScreenChanged.connect(self._fullscreen_changed)
            self.installEventFilter(self)
            self._install_child_filters()

        def _install_child_filters(self):
            for ch in self.findChildren(QWidget):
                ch.installEventFilter(self)

        def eventFilter(self, watched, event):
            etype = event.type()
            if etype == QEvent.Type.ChildAdded:
                child = event.child()
                if isinstance(child, QWidget):
                    child.installEventFilter(self)
            elif etype == QEvent.Type.MouseButtonDblClick and watched is not self:
                if event.button() == Qt.MouseButton.LeftButton:
                    self.setFullScreen(not self.isFullScreen())
                    return True
            elif etype == QEvent.Type.KeyPress and watched is not self:
                if self._handle_key(event):
                    return True
            return super().eventFilter(watched, event)

        def _handle_key(self, e) -> bool:
            key = e.key()
            if key == Qt.Key.Key_Escape and self.isFullScreen():
                self.setFullScreen(False)
                e.accept()
                return True
            if key in (Qt.Key.Key_F, Qt.Key.Key_F11):
                self.setFullScreen(not self.isFullScreen())
                e.accept()
                return True
            if key == Qt.Key.Key_Space:
                self.toggle_play_requested.emit()
                e.accept()
                return True
            if key == Qt.Key.Key_Left:
                self.seek_delta_requested.emit(-5000)
                e.accept()
                return True
            if key == Qt.Key.Key_Right:
                self.seek_delta_requested.emit(5000)
                e.accept()
                return True
            return False

        def setFullScreen(self, full: bool):
            self._changing_fullscreen = True
            try:
                if full:
                    # Ochranná lhůta proti přechodnému X11/WM signálu WindowNoState při mapování okna
                    self._fs_enter_guard_until = time.monotonic() + 0.75
                    if self._embedded_parent is None:
                        parent = self.parentWidget()
                        if isinstance(parent, QStackedWidget):
                            self._embedded_parent = parent
                            self._embedded_index = parent.indexOf(self)
                            parent.removeWidget(self)
                            self.setParent(None, Qt.WindowType.Window)
                    super().setFullScreen(True)
                    self.showFullScreen()
                    self.raise_()
                    self.activateWindow()
                    self.setFocus()
                else:
                    self._fs_enter_guard_until = 0.0
                    super().setFullScreen(False)
                    parent = self._embedded_parent
                    if parent is not None:
                        index = self._embedded_index
                        self._embedded_parent = None
                        self._embedded_index = -1
                        self.setParent(parent, Qt.WindowType.Widget)
                        parent.insertWidget(index, self)
                        parent.setCurrentWidget(self)
                        if parent.layout():
                            parent.layout().activate()
                        self.show()
            finally:
                self._changing_fullscreen = False
                self._install_child_filters()

        def _fullscreen_changed(self, full: bool):
            if not full and self._embedded_parent is not None and not self._changing_fullscreen:
                # Ignoruj přechodný X11/WM stav během vstupu do fullscreenu
                if time.monotonic() < self._fs_enter_guard_until:
                    return
                QTimer.singleShot(120, self._restore_if_normal)

        def _restore_if_normal(self):
            if (
                self._embedded_parent is not None
                and not self.isFullScreen()
                and time.monotonic() >= self._fs_enter_guard_until
            ):
                self.setFullScreen(False)

        def closeEvent(self, e):
            if self._embedded_parent is not None:
                e.ignore()
                self.setFullScreen(False)
            else:
                super().closeEvent(e)

        def mouseDoubleClickEvent(self, e):
            if e.button() == Qt.MouseButton.LeftButton:
                self.setFullScreen(not self.isFullScreen())
                e.accept()
                return
            super().mouseDoubleClickEvent(e)

        def keyPressEvent(self, e):
            if not self._handle_key(e):
                super().keyPressEvent(e)


class _MediaStage(QStackedWidget):
    """Plocha plakát/video: drží poměr 16:9 a roste s oknem (240×135 až 420×236)."""

    def sizeHint(self):
        return QSize(280, 158)


class _MediaFileFilter(QSortFilterProxyModel):
    """Adresáře zůstávají průchozí; filtrují se jen dokončená média."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.query = ""
        self.kind = 0

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole and 0 <= section < 4:
            return ("Název", "Velikost", "Typ", "Změněno")[section]
        return super().headerData(section, orientation, role)

    def filterAcceptsRow(self, row, parent):
        model = self.sourceModel()
        index = model.index(row, 0, parent)
        if model.isDir(index):
            return model.fileName(index) != ".thumbs"
        path = Path(model.filePath(index))
        ext = path.suffix.lower()
        allowed = MEDIA_EXTS | PLAYER_VIDEO_EXTS
        if self.kind == 1:
            allowed = PLAYER_VIDEO_EXTS
        elif self.kind == 2:
            allowed = MEDIA_EXTS - PLAYER_VIDEO_EXTS
        return ext in allowed and self.query in path.name.casefold()


class MediaBrowserDialog(QDialog):
    """Procházení existujících médií bez jejich přidávání do přepisovací fronty."""

    def __init__(self, folder: str, parent=None):
        super().__init__(parent)
        c = themes.get_colors()
        self.setWindowTitle("Whisper Stahovač — Procházet média")
        self.resize(820, 540)
        self.setMinimumSize(520, 360)
        self.selected_files = []
        self.autoplay = False
        self._history = []
        self._directory = ""
        start = Path(folder or Path.home()).expanduser().absolute()
        while not start.is_dir() and start != start.parent:
            start = start.parent
        self._home = str(start)

        self.setStyleSheet(f"""
            {themes.build_tooltip_stylesheet(c)}
            QDialog {{ background: #101820; color: {c['text']}; }}
            QLabel {{ color: {c['text']}; background: transparent; }}
            QTreeView, QLineEdit, QComboBox {{ background: #0b1218; color: {c['text']};
                border: 1px solid {c['accent']}; border-radius: 4px; padding: 4px; }}
            QTreeView {{ alternate-background-color: #15232c; }}
            QTreeView::item:selected {{ background: {c['accent']}; color: #000; }}
            QHeaderView::section {{ background: #1b2a34; color: {c['text']}; padding: 6px; }}
            QPushButton {{ background: #233b2a; color: {c['text']}; padding: 6px 10px;
                border: 1px solid {c['accent']}; border-radius: 4px; }}
            QPushButton:disabled {{ color: #78858c; border-color: #46535a; }}
            QPushButton:hover {{ background: {c['accent']}; color: #000; }}
        """)
        layout = QVBoxLayout(self)
        nav = QHBoxLayout()
        self._back = QPushButton("Zpět")
        self._back.clicked.connect(self._go_back)
        nav.addWidget(self._back)
        self._up = QPushButton("O úroveň výš")
        self._up.clicked.connect(lambda: self._navigate(str(Path(self._directory).parent)))
        nav.addWidget(self._up)
        home = QPushButton("Stažené")
        home.clicked.connect(lambda: self._navigate(self._home))
        nav.addWidget(home)
        choose = QPushButton("Jiná složka…")
        choose.clicked.connect(self._choose_folder)
        nav.addWidget(choose)
        nav.addStretch()
        layout.addLayout(nav)

        self._path = QLineEdit()
        self._path.setReadOnly(True)
        self._path.setAccessibleName("Aktuální složka médií")
        layout.addWidget(self._path)

        filters = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Hledat podle názvu v této složce…")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._filter_changed)
        filters.addWidget(self._search, 1)
        self._kind = QComboBox()
        self._kind.addItems(["Videa i hudba", "Jen videa", "Jen hudba"])
        self._kind.currentIndexChanged.connect(self._filter_changed)
        filters.addWidget(self._kind)
        layout.addLayout(filters)

        self._model = QFileSystemModel(self)
        self._model.setReadOnly(True)
        self._model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot)
        self._proxy = _MediaFileFilter(self)
        self._proxy.setSourceModel(self._model)
        self._view = QTreeView()
        self._view.setAccessibleName("Složky a média")
        self._view.setModel(self._proxy)
        self._view.setRootIsDecorated(False)
        self._view.setItemsExpandable(False)
        self._view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._view.setAlternatingRowColors(True)
        self._view.setSortingEnabled(True)
        self._view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self._view.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._view.setColumnWidth(1, 90)
        self._view.setColumnWidth(2, 120)
        self._view.setColumnWidth(3, 150)
        self._view.doubleClicked.connect(self._double_clicked)
        self._view.selectionModel().selectionChanged.connect(self._selection_changed)
        layout.addWidget(self._view, 1)

        self._status = QLabel("Dvojklik otevře složku nebo přehraje soubor.")
        layout.addWidget(self._status)

        actions = QHBoxLayout()
        self._all = QPushButton("Vybrat všechna média")
        self._all.clicked.connect(self._view.selectAll)
        actions.addWidget(self._all)
        actions.addStretch()
        self._add = QPushButton("Přidat do fronty")
        self._add.clicked.connect(lambda: self._accept_files(False))
        actions.addWidget(self._add)
        self._play = QPushButton("Přehrát vybrané")
        self._play.clicked.connect(lambda: self._accept_files(True))
        actions.addWidget(self._play)
        close = QPushButton("Zavřít")
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        layout.addLayout(actions)

        self._navigate(self._home, remember=False)
        self._selection_changed()

    def _navigate(self, folder, remember=True):
        path = Path(folder).absolute()
        if not path.is_dir():
            return False
        if remember and self._directory and str(path) != self._directory:
            self._history.append(self._directory)
        self._directory = str(path)
        source_root = self._model.setRootPath(self._directory)
        self._view.setRootIndex(self._proxy.mapFromSource(source_root))
        self._view.clearSelection()
        self._path.setText(self._directory)
        self._path.setToolTip(self._directory)
        self._back.setEnabled(bool(self._history))
        self._up.setEnabled(path != path.parent)
        self._selection_changed()
        return True

    def _go_back(self):
        while self._history:
            if self._navigate(self._history.pop(), remember=False):
                break
        self._back.setEnabled(bool(self._history))

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Procházet média ve složce", self._directory)
        if folder:
            self._navigate(folder)

    def _filter_changed(self, _value=None):
        self._proxy.query = self._search.text().strip().casefold()
        self._proxy.kind = self._kind.currentIndex()
        self._proxy.invalidateFilter()
        self._selection_changed()

    def _selected_paths(self):
        paths = []
        for index in sorted(self._view.selectionModel().selectedRows(), key=lambda i: i.row()):
            path = self._model.filePath(self._proxy.mapToSource(index))
            if os.path.isfile(path) and Path(path).suffix.lower() in MEDIA_EXTS | PLAYER_VIDEO_EXTS:
                paths.append(path)
        return paths

    def _selection_changed(self, *_args):
        count = len(self._selected_paths())
        self._add.setEnabled(count > 0)
        self._play.setEnabled(count > 0)
        self._status.setText(f"Vybráno médií: {count} · Dvojklik přehraje soubor nebo otevře složku.")

    def _double_clicked(self, index):
        source = self._proxy.mapToSource(index)
        path = self._model.filePath(source)
        if self._model.isDir(source):
            self._navigate(path)
        elif os.path.isfile(path):
            self.selected_files = [path]
            self.autoplay = True
            self.accept()

    def _accept_files(self, autoplay):
        paths = self._selected_paths()
        if paths:
            self.selected_files = paths
            self.autoplay = autoplay
            self.accept()
        else:
            self._selection_changed()


class JumpSlider(QSlider):
    """QSlider s přímým skokem na kliknutí kamkoliv na časovou osu."""

    def _val_from_x(self, x):
        w = self.width()
        if w <= 0:
            return self.minimum()
        handle_w = 16
        usable_w = max(1, w - handle_w)
        rel_x = max(0.0, min(float(x - handle_w / 2), float(usable_w)))
        ratio = rel_x / usable_w
        return int(round(self.minimum() + ratio * (self.maximum() - self.minimum())))

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            val = self._val_from_x(ev.position().x())
            self.setValue(val)
            self.sliderMoved.emit(val)
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if ev.buttons() & Qt.MouseButton.LeftButton:
            val = self._val_from_x(ev.position().x())
            self.setValue(val)
            self.sliderMoved.emit(val)
        super().mouseMoveEvent(ev)


class MediaPlayerPanel(QWidget):
    """Kompaktní multi-přehrávač v panelu náhledu (video + audio + fronta + celá obrazovka)."""

    def __init__(self, poster_label: QLabel, parent=None, media_directory_provider=None):
        super().__init__(parent)
        self._media_directory_provider = media_directory_provider
        self._items = []
        self._index = -1
        self._suppress = False
        self._dragging = False
        self._poster = poster_label
        self._player = None
        self._audio = None
        self._video = None
        self._transport_buttons = []
        self._build_ui()

        if MULTIMEDIA_AVAILABLE:
            self._audio = QAudioOutput(self)
            self._player = QMediaPlayer(self)
            self._player.setAudioOutput(self._audio)
            self._player.setVideoOutput(self._video)
            self._audio.setVolume(0.8)
            self._player.positionChanged.connect(self._on_position)
            self._player.durationChanged.connect(self._on_duration)
            self._player.playbackStateChanged.connect(self._on_state)
            self._player.mediaStatusChanged.connect(self._on_status)
            self._player.seekableChanged.connect(lambda _value: self._refresh_enabled())
            self._player.errorOccurred.connect(self._on_error)
            self._video.toggle_play_requested.connect(self.toggle_play)
            self._video.seek_delta_requested.connect(self.seek_by)
        self._refresh_enabled()

    def _control_icon(self, kind: str) -> QIcon:
        c = themes.get_colors()
        return draw_player_icon(kind, c["text"], 16)

    def _build_ui(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(5)

        self._stack = _MediaStage()
        self._stack.setFixedSize(240, 135)
        self._poster.setCursor(Qt.CursorShape.PointingHandCursor)
        self._poster.setToolTip("Dvojklik = spustit video na celou obrazovku")
        self._poster.installEventFilter(self)
        self._stack.addWidget(self._poster)
        if MULTIMEDIA_AVAILABLE:
            self._video = _VideoSurface()
            self._video.setStyleSheet("background: #000; border-radius: 6px;")
            self._video.setCursor(Qt.CursorShape.PointingHandCursor)
            self._stack.addWidget(self._video)
        stage_row = QHBoxLayout()
        stage_row.setContentsMargins(0, 0, 0, 0)
        stage_row.addStretch()
        stage_row.addWidget(self._stack)
        stage_row.addStretch()
        v.addLayout(stage_row)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        def _btn(icon_kind: str, tip: str, slot, w: int = 30):
            b = QPushButton()
            b.setFixedSize(w, 26)
            b._icon_kind = icon_kind  # type: ignore[attr-defined]
            b.setIcon(self._control_icon(icon_kind))
            b.setIconSize(QSize(16, 16))
            b.setAccessibleName(tip)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            self._transport_buttons.append(b)
            return b

        row_ctrl = QHBoxLayout()
        row_ctrl.setSpacing(4)
        self._btn_prev = _btn("prev", "Předchozí položka", self.prev)
        self._btn_play = _btn("play", "Přehrát / Pozastavit", self.toggle_play, 40)
        self._btn_stop = _btn("stop", "Zastavit přehrávání", self.stop)
        self._btn_next = _btn("next", "Další položka", self.next)
        self._btn_fullscreen = _btn("fullscreen", "Celá obrazovka (nebo dvojklik na video)", self.toggle_fullscreen)
        for b in (self._btn_prev, self._btn_play, self._btn_stop, self._btn_next, self._btn_fullscreen):
            row_ctrl.addWidget(b)
        row_ctrl.addStretch()
        self._btn_folder = _btn("folder", "Otevřít soubor ve složce", self.open_folder)
        self._btn_clear = _btn("clear", "Vyprázdnit frontu přehrávače", self.clear)
        row_ctrl.addWidget(self._btn_folder)
        row_ctrl.addWidget(self._btn_clear)
        v.addLayout(row_ctrl)

        self._seek = JumpSlider(Qt.Orientation.Horizontal)
        self._seek.setObjectName("mediaSeek")
        self._seek.setRange(0, 0)
        self._seek.setFixedHeight(24)
        self._seek.setCursor(Qt.CursorShape.PointingHandCursor)
        self._seek.setToolTip("Časová osa — kliknutím kamkoliv skočíš v přehrávání")
        self._seek.setStyleSheet("""
            QSlider#mediaSeek { background: transparent; height: 24px; }
            QSlider#mediaSeek::groove:horizontal {
                height: 8px; background: rgba(30, 41, 59, 0.95);
                border: 1px solid rgba(56, 189, 248, 0.5); border-radius: 4px;
            }
            QSlider#mediaSeek::sub-page:horizontal {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #38bdf8);
                border: 1px solid #38bdf8; border-radius: 4px;
            }
            QSlider#mediaSeek::handle:horizontal {
                background: #ffffff; border: 2px solid #0284c7;
                width: 16px; height: 16px; margin: -4px 0; border-radius: 8px;
            }
            QSlider#mediaSeek::handle:horizontal:hover {
                background: #38bdf8; border: 2px solid #ffffff;
                width: 18px; height: 18px; margin: -5px 0; border-radius: 9px;
            }
        """)
        self._seek.sliderPressed.connect(self._on_seek_press)
        self._seek.sliderReleased.connect(self._on_seek_release)
        self._seek.sliderMoved.connect(self._on_seek_move)
        v.addWidget(self._seek)

        row_time = QHBoxLayout()
        row_time.setSpacing(4)
        self._lbl_time = QLabel("0:00 / 0:00")
        row_time.addWidget(self._lbl_time)
        row_time.addStretch()
        self._lbl_track = QLabel("")
        row_time.addWidget(self._lbl_track)
        v.addLayout(row_time)

        self._combo = QComboBox()
        self._combo.setToolTip("Fronta přehrávání — výběr videa nebo skladby")
        self._combo.setFixedHeight(26)
        self._combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._combo.setStyleSheet("""
            QComboBox {
                background: rgba(15, 23, 42, 0.82); border: 1px solid rgba(56, 189, 248, 0.45);
                border-radius: 5px; color: #f1f5f9; font-size: 11px; padding: 2px 8px;
            }
            QComboBox:hover { border-color: #38bdf8; }
            QComboBox::drop-down { border: none; width: 18px; }
        """)
        self._combo.currentIndexChanged.connect(self._on_combo)
        v.addWidget(self._combo)

        row_mix = QHBoxLayout()
        row_mix.setSpacing(4)
        self._btn_mute = _btn("volume", "Ztlumit / Zapnout zvuk", self.toggle_mute, 28)
        row_mix.addWidget(self._btn_mute)
        self._vol = JumpSlider(Qt.Orientation.Horizontal)
        self._vol.setObjectName("mediaVol")
        self._vol.setRange(0, 100)
        self._vol.setValue(80)
        self._vol.setFixedHeight(18)
        self._vol.setCursor(Qt.CursorShape.PointingHandCursor)
        self._vol.setToolTip("Hlasitost — kliknutím kamkoliv nastavíš úroveň")
        self._vol.setStyleSheet("""
            QSlider#mediaVol { background: transparent; height: 18px; }
            QSlider#mediaVol::groove:horizontal {
                height: 6px; background: rgba(30, 41, 59, 0.85);
                border: 1px solid rgba(148, 163, 184, 0.35); border-radius: 3px;
            }
            QSlider#mediaVol::sub-page:horizontal {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #10b981, stop:1 #34d399);
                border-radius: 3px;
            }
            QSlider#mediaVol::handle:horizontal {
                background: #ffffff; border: 2px solid #10b981;
                width: 12px; height: 12px; margin: -3px 0; border-radius: 6px;
            }
            QSlider#mediaVol::handle:horizontal:hover {
                background: #34d399; border: 2px solid #ffffff;
            }
        """)
        self._vol.valueChanged.connect(self._on_volume)
        row_mix.addWidget(self._vol, 1)

        self._speed = QComboBox()
        self._speed.addItems(["0.5x", "0.75x", "1.0x", "1.25x", "1.5x", "2.0x"])
        self._speed.setCurrentText("1.0x")
        self._speed.setFixedWidth(62)
        self._speed.setStyleSheet("QComboBox { min-width: 0px; padding: 2px 16px 2px 4px; } QComboBox::drop-down { width: 14px; }")
        self._speed.setToolTip("Rychlost přehrávání")
        self._speed.currentTextChanged.connect(self._on_speed)
        row_mix.addWidget(self._speed)
        v.addLayout(row_mix)

        self._btn_browse = QPushButton(" Procházet média")
        self._btn_browse.setToolTip("Otevřít stažené soubory a podsložky, vybrat hudbu nebo video k přehrání")
        self._btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_browse.clicked.connect(self.browse_media)
        v.addWidget(self._btn_browse)

        self._warn_lbl = None
        if not MULTIMEDIA_AVAILABLE:
            self._warn_lbl = QLabel("⚠️ QtMultimedia chybí — přehrávání jen v systému")
            self._warn_lbl.setWordWrap(True)
            v.addWidget(self._warn_lbl)

        self.apply_theme(themes.get_colors())

    def eventFilter(self, watched, event):
        # Dvojklik na náhledový obrázek (plakát) → pokud je ve frontě video, spustí ho na celou obrazovku
        if watched is self._poster and event.type() == QEvent.Type.MouseButtonDblClick:
            if event.button() == Qt.MouseButton.LeftButton:
                self.toggle_fullscreen()
                return True
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Plynule zvětší 16:9 okno přehrávače v maximalizovaném okně, ale respektuje i dostupnou výšku
        parent_h = self.parentWidget().height() if self.parentWidget() is not None else 420
        max_h_by_parent = max(84, min(220, parent_h - 325))
        # Respektuj i vlastní aktuální výšku panelu (ovládací prvky pod náhledem zaberou ~178 px)
        if self.height() > 220:
            max_h_by_self = max(72, self.height() - 178)
            max_h = min(max_h_by_parent, max_h_by_self)
        else:
            max_h = max_h_by_parent
        avail_w = max(128, self.width() - 8)
        target_h = min(max_h, int(round(min(392, avail_w) * 9 / 16)))
        target_h = max(72, target_h)
        target_w = int(round(target_h * 16 / 9))
        if self._stack.width() != target_w or self._stack.height() != target_h:
            self._stack.setFixedSize(target_w, target_h)
            self._poster.setFixedSize(target_w, target_h)
            self.updateGeometry()
            if self.layout() is not None:
                self.layout().activate()

    def apply_theme(self, c: Dict[str, str]):
        accent = c["accent"]
        dim = c["text_dim"]
        txt = c["text"]
        btn_css = f"""
            QPushButton {{ background: rgba(0,0,0,125); color: {txt};
                           border: 1px solid {accent}; border-radius: 5px; padding: 0px; }}
            QPushButton:hover {{ background: {accent}; color: #000; }}
            QPushButton:disabled {{ color: #555; border-color: #444; background: rgba(0,0,0,50); }}
        """
        for b in self._transport_buttons:
            b.setStyleSheet(btn_css)
            kind = getattr(b, "_icon_kind", None)
            if kind:
                b.setIcon(self._control_icon(kind))
        self._lbl_time.setStyleSheet(f"color: {txt}; font-size: 11px; font-weight: bold; background: transparent;")
        self._lbl_track.setStyleSheet(f"color: {txt}; font-size: 11px; font-weight: bold; background: transparent;")
        self._btn_browse.setIcon(self._control_icon("folder"))
        self._btn_browse.setIconSize(QSize(15, 15))
        self._btn_browse.setStyleSheet(
            f"QPushButton {{ min-width: 0px; padding: 5px 8px; color: {txt}; "
            f"background: rgba(0,0,0,125); border: 1px solid {accent}; border-radius: 5px; }} "
            f"QPushButton:hover {{ background: {accent}; color: #000000; }}"
        )
        if self._warn_lbl is not None:
            self._warn_lbl.setStyleSheet(f"color: {dim}; font-size: 9px; background: transparent;")
        self._update_mute_button()

    # ── fronta ────────────────────────────────────────────────────────────
    def browse_media(self):
        folder = self._media_directory_provider() if self._media_directory_provider else str(Path.home())
        dialog = MediaBrowserDialog(folder, self)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.queue_media(dialog.selected_files, autoplay=dialog.autoplay)
        finally:
            dialog.deleteLater()

    def queue_media(self, paths, autoplay=False):
        accepted = []
        for path in paths:
            if not os.path.isfile(path) or Path(path).suffix.lower() not in MEDIA_EXTS | PLAYER_VIDEO_EXTS:
                continue
            p = Path(path)
            title = f"{p.parent.name} — {p.name}" if p.stem in {"audio", "video"} else p.stem
            self.add_media(path, title, select=False)
            accepted.append(os.path.normcase(os.path.abspath(path)))
        if autoplay and accepted:
            first = next(
                i for i, (path, _title) in enumerate(self._items)
                if os.path.normcase(path) == accepted[0]
            )
            self._load(first, autoplay=True)

    def add_media(self, path: str, title: str = "", select: bool = True):
        if not path:
            return
        try:
            if not os.path.isfile(path):
                return
        except OSError:
            return
        p = os.path.abspath(path)
        for i, (ep, _) in enumerate(self._items):
            if os.path.normcase(ep) == os.path.normcase(p):
                if select:
                    self._load(i, autoplay=False)
                return
        name = (title or Path(p).name).strip()
        icon = "🎬" if Path(p).suffix.lower() in PLAYER_VIDEO_EXTS else "🎵"
        self._items.append((p, name))
        self._suppress = True
        self._combo.addItem(f"{icon} {name[:48]}", p)
        self._suppress = False
        if select or self._index < 0:
            self._load(len(self._items) - 1, autoplay=False)
        self._lbl_track.setText(f"{self._index + 1}/{len(self._items)}")
        self._refresh_enabled()

    def clear(self):
        self.stop()
        self._items.clear()
        self._index = -1
        self._suppress = True
        self._combo.clear()
        self._suppress = False
        self._seek.setRange(0, 0)
        self._lbl_time.setText("0:00 / 0:00")
        self._lbl_track.setText("")
        self._show_video(False)
        self._refresh_enabled()

    def _current_is_video(self) -> bool:
        if 0 <= self._index < len(self._items):
            return Path(self._items[self._index][0]).suffix.lower() in PLAYER_VIDEO_EXTS
        return False

    def _load(self, i: int, autoplay: bool):
        if not (0 <= i < len(self._items)):
            return
        self._index = i
        path, _name = self._items[i]
        self._suppress = True
        self._combo.setCurrentIndex(i)
        self._suppress = False
        self._lbl_track.setText(f"{i + 1}/{len(self._items)}")
        self._show_video(Path(path).suffix.lower() in PLAYER_VIDEO_EXTS)
        self._refresh_enabled()
        if self._player is None:
            return
        self._player.setSource(QUrl.fromLocalFile(path))
        if autoplay:
            self._player.play()

    def _show_video(self, on: bool):
        if not on and self._video is not None:
            self._video.setFullScreen(False)
        self._stack.setCurrentIndex(1 if (on and MULTIMEDIA_AVAILABLE) else 0)

    def hideEvent(self, event):
        if self._video is not None:
            self._video.setFullScreen(False)
        super().hideEvent(event)

    def _refresh_enabled(self):
        has = len(self._items) > 0
        for b in (self._btn_play, self._btn_stop, self._btn_folder, self._btn_clear):
            b.setEnabled(has)
        self._btn_prev.setEnabled(has and self._index > 0)
        self._btn_next.setEnabled(has and 0 <= self._index < len(self._items) - 1)
        self._btn_fullscreen.setEnabled(bool(MULTIMEDIA_AVAILABLE and has and self._current_is_video()))
        self._combo.setEnabled(has)
        self._vol.setEnabled(MULTIMEDIA_AVAILABLE)
        self._speed.setEnabled(MULTIMEDIA_AVAILABLE)
        if not MULTIMEDIA_AVAILABLE:
            self._btn_play.setToolTip("Přehrát v systémovém přehrávači")
            for b in (self._btn_stop, self._btn_prev, self._btn_next, self._btn_mute, self._btn_fullscreen):
                b.setEnabled(False)
        self._seek.setEnabled(bool(self._player and self._player.isSeekable()))

    # ── transport ─────────────────────────────────────────────────────────
    def toggle_fullscreen(self):
        """Přepne aktuální video na celou obrazovku a zpět (spustí ho, pokud je zatím jen na plakátu)."""
        if not MULTIMEDIA_AVAILABLE or self._video is None or self._player is None:
            return
        if self._video.isFullScreen():
            self._video.setFullScreen(False)
            return
        # Najdi aktuální (nebo první dostupné) video ve frontě
        if self._index < 0 and self._items:
            vid_idx = next(
                (i for i, (p, _t) in enumerate(self._items) if Path(p).suffix.lower() in PLAYER_VIDEO_EXTS),
                -1,
            )
            if vid_idx >= 0:
                self._load(vid_idx, autoplay=True)
        if not self._current_is_video():
            return
        if self._player.source().isEmpty():
            self._load(self._index, autoplay=True)
        else:
            self._show_video(True)
            if self._player.playbackState() == QMediaPlayer.PlaybackState.StoppedState:
                self._player.play()
        self._video.setFullScreen(True)

    def seek_by(self, delta_ms: int):
        if self._player is None or not self._player.isSeekable():
            return
        dur = max(0, self._player.duration())
        pos = max(0, min(dur, self._player.position() + int(delta_ms)))
        self._player.setPosition(pos)

    def toggle_play(self):
        if self._player is None:
            self.open_external()
            return
        if self._index < 0 and self._items:
            self._load(0, autoplay=True)
            return
        if self._player.source().isEmpty() and self._index >= 0:
            self._load(self._index, autoplay=True)
            return
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        else:
            self.play()

    def play(self):
        if self._player is None:
            self.open_external()
        elif self._index >= 0:
            if self._player.source().isEmpty():
                self._load(self._index, autoplay=True)
            else:
                self._player.play()

    def stop(self):
        if self._player is not None:
            self._player.stop()
            self._player.setSource(QUrl())
        self._seek.setValue(0)
        self._seek.setRange(0, 0)
        self._lbl_time.setText("0:00 / 0:00")
        self._show_video(False)
        self._refresh_enabled()

    def next(self):
        if self._index < len(self._items) - 1:
            self._load(self._index + 1, autoplay=True)

    def prev(self):
        if self._index > 0:
            self._load(self._index - 1, autoplay=True)

    def toggle_mute(self):
        if self._audio is None:
            return
        self._audio.setMuted(not self._audio.isMuted())
        self._update_mute_button()

    def _update_mute_button(self):
        muted = bool(self._audio and self._audio.isMuted())
        kind = "mute" if muted else "volume"
        self._btn_mute._icon_kind = kind  # type: ignore[attr-defined]
        self._btn_mute.setIcon(self._control_icon(kind))
        tip = "Zapnout zvuk" if muted else "Ztlumit"
        self._btn_mute.setToolTip(tip)
        self._btn_mute.setAccessibleName(tip)

    def open_folder(self):
        if self._index < 0:
            return
        open_path_in_file_manager(self._items[self._index][0])

    def open_external(self):
        if self._index < 0:
            return
        open_path_externally(self._items[self._index][0])

    # ── nastavení ─────────────────────────────────────────────────────────
    def volume(self) -> int:
        return int(self._vol.value())

    def set_volume(self, val):
        try:
            self._vol.setValue(max(0, min(100, int(val))))
        except (TypeError, ValueError):
            pass

    def speed(self) -> str:
        return self._speed.currentText()

    def set_speed(self, txt):
        if txt and self._speed.findText(str(txt)) >= 0:
            self._speed.setCurrentText(str(txt))

    # ── sloty ─────────────────────────────────────────────────────────────
    def _on_combo(self, i):
        if not self._suppress and i >= 0:
            self._load(i, autoplay=True)

    def _on_volume(self, val):
        if self._audio is not None:
            self._audio.setVolume(val / 100.0)
            if self._audio.isMuted() and val > 0:
                self._audio.setMuted(False)
                self._update_mute_button()

    def _on_speed(self, txt):
        if self._player is not None:
            try:
                self._player.setPlaybackRate(float(str(txt).rstrip("xX")))
            except ValueError:
                pass

    def _on_seek_press(self):
        self._dragging = True
        if self._player is not None:
            self._player.setPosition(self._seek.value())

    def _on_seek_release(self):
        self._dragging = False
        if self._player is not None:
            self._player.setPosition(self._seek.value())

    def _on_seek_move(self, val):
        if self._player is not None:
            self._lbl_time.setText(f"{_fmt_ms(val)} / {_fmt_ms(self._player.duration())}")

    def _on_position(self, pos):
        if not self._dragging:
            self._seek.setValue(pos)
            self._lbl_time.setText(f"{_fmt_ms(pos)} / {_fmt_ms(self._player.duration())}")

    def _on_duration(self, dur):
        self._seek.setRange(0, max(0, dur))
        self._lbl_time.setText(f"{_fmt_ms(self._player.position())} / {_fmt_ms(dur)}")

    def _on_state(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        kind = "pause" if playing else "play"
        self._btn_play._icon_kind = kind  # type: ignore[attr-defined]
        self._btn_play.setIcon(self._control_icon(kind))
        tip = "Pozastavit" if playing else "Přehrát"
        self._btn_play.setToolTip(tip)
        self._btn_play.setAccessibleName(tip)

    def _on_status(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self._index < len(self._items) - 1:
                self._load(self._index + 1, autoplay=True)
            else:
                self._on_state(QMediaPlayer.PlaybackState.StoppedState)
        self._refresh_enabled()

    def _on_error(self, err, msg=""):
        if err != QMediaPlayer.Error.NoError:
            self._lbl_time.setText(f"⚠️ {str(msg)[:34] or 'nelze přehrát'}")


class _ThumbWorker(QThread):
    """Na pozadí vyřízne ffmpegem jeden snímek z videa jako náhled do galerie (stabilní SHA-1 cache)."""

    thumb_ready = pyqtSignal(str, str)

    def __init__(self, jobs, cache_dir):
        super().__init__()
        self.jobs = list(jobs)
        self.cache_dir = str(cache_dir)
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
        except OSError:
            return
        ffmpeg_exe: Optional[str] = None
        for media in self.jobs:
            if self._stop:
                return
            try:
                st = os.stat(media)
                raw_key = f"{os.path.normcase(os.path.basename(media))}|{st.st_size}|{int(st.st_mtime)}".encode("utf-8")
                key = hashlib.sha1(raw_key).hexdigest()[:20] + ".jpg"
                out = os.path.join(self.cache_dir, key)
                if os.path.isfile(out):
                    self.thumb_ready.emit(media, out)
                    continue
                if ffmpeg_exe is None:
                    ffmpeg_exe = get_ffmpeg_exe()
                if not ffmpeg_exe:
                    return
                subprocess.run(
                    [ffmpeg_exe, "-nostdin", "-ss", "5", "-i", media, "-frames:v", "1", "-vf", "scale=160:-2", "-y", out],
                    capture_output=True,
                    timeout=25,
                    **SUBPROCESS_FLAGS,
                )
                if not os.path.isfile(out):
                    subprocess.run(
                        [ffmpeg_exe, "-nostdin", "-i", media, "-frames:v", "1", "-vf", "scale=160:-2", "-y", out],
                        capture_output=True,
                        timeout=25,
                        **SUBPROCESS_FLAGS,
                    )
                if os.path.isfile(out) and not self._stop:
                    self.thumb_ready.emit(media, out)
            except Exception:
                continue


class RecentGallery(QWidget):
    """Dlaždice dříve stažených videí ve volném místě pod přehrávačem."""

    play_requested = pyqtSignal(str, str)
    clear_player_requested = pyqtSignal()
    history_cleared = pyqtSignal(float)
    log_requested = pyqtSignal(str)

    MAX_TILES = 12
    COLS = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self._folder: Optional[Path] = None
        self._cleared_after: float = 0.0
        self._worker: Optional[_ThumbWorker] = None
        self._tiles: Dict[str, QToolButton] = {}
        self._build_ui()

    def _build_ui(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 0)
        v.setSpacing(3)

        head = QHBoxLayout()
        head.setSpacing(6)
        self._lbl = QLabel("🕘 Dřív stažené")
        head.addWidget(self._lbl)
        head.addStretch()

        self._btn_clear_history = QPushButton("🧹 Vyčistit historii")
        self._btn_clear_history.setFixedHeight(22)
        self._btn_clear_history.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_clear_history.setToolTip(
            "Pročistit okno přehrávače a historii zobrazených stažení\n"
            "(uložená videa a skladby na disku zůstanou nedotčené)"
        )
        self._btn_clear_history.clicked.connect(self.clear_history)
        head.addWidget(self._btn_clear_history)
        v.addLayout(head)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet(
            "QScrollArea { background: transparent; }"
            "QScrollBar:vertical { background: transparent; width: 6px; }"
            "QScrollBar::handle:vertical { background: rgba(255,255,255,70); border-radius: 3px; min-height: 18px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"
        )
        self._scroll.setMinimumHeight(0)
        self.setMinimumHeight(0)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        self._grid = QGridLayout(inner)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(4)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._scroll.setWidget(inner)
        v.addWidget(self._scroll, 1)

        self.apply_theme(themes.get_colors())

    def apply_theme(self, c: Dict[str, str]):
        self._lbl.setStyleSheet(f"color: {c['text_dim']}; font-size: 11px; font-weight: bold; background: transparent;")
        self._btn_clear_history.setStyleSheet(f"""
            QPushButton {{
                background: rgba(0, 0, 0, 120); border: 1px solid {c['accent']};
                border-radius: 4px; color: {c['text']}; font-size: 11px; font-weight: bold; padding: 1px 9px;
            }}
            QPushButton:hover {{
                background: {c['accent']}; color: #000000;
            }}
        """)
        tile_css = f"""
            QToolButton {{ background: rgba(0,0,0,110); color: {c['text_dim']};
                           border: 1px solid rgba(255,255,255,30); border-radius: 5px;
                           font-size: 8px; padding: 1px; }}
            QToolButton:hover {{ border-color: {c['accent']}; color: {c['text']}; }}
        """
        for btn in self._tiles.values():
            btn.setStyleSheet(tile_css)

    def set_cleared_after(self, ts: float):
        try:
            self._cleared_after = max(0.0, float(ts or 0.0))
        except (TypeError, ValueError):
            self._cleared_after = 0.0

    def set_folder(self, folder):
        self._folder = Path(folder) if folder else None
        self.refresh()

    @staticmethod
    def _file_timestamp(path: Path) -> float:
        st = path.stat()
        return max(st.st_mtime, st.st_ctime)

    def _scan(self, ignore_cleared: bool = False):
        if not self._folder or not self._folder.is_dir():
            return []
        per_dir = {}
        try:
            entries = [self._folder] + [d for d in self._folder.iterdir() if d.is_dir()]
        except OSError:
            return []
        cutoff = 0.0 if ignore_cleared else self._cleared_after
        for d in entries:
            if d.name == ".thumbs":
                continue
            try:
                files = [f for f in d.iterdir() if f.is_file()]
            except OSError:
                continue
            best = None
            for f in files:
                ext = f.suffix.lower()
                if ext not in MEDIA_EXTS:
                    continue
                try:
                    ts = self._file_timestamp(f)
                except OSError:
                    continue
                if cutoff > 0.0 and ts <= cutoff:
                    continue
                is_vid = ext in PLAYER_VIDEO_EXTS
                if best is None or (is_vid and not best[0]):
                    best = (is_vid, f, ts)
            if best:
                per_dir[str(d)] = best
        items = sorted(per_dir.values(), key=lambda t: t[2], reverse=True)
        return [
            (str(f), f.parent.name if f.parent != self._folder else f.stem)
            for _isv, f, _m in items[: self.MAX_TILES]
        ]

    def refresh(self):
        for i in reversed(range(self._grid.count())):
            w = self._grid.itemAt(i).widget()
            if w:
                w.setParent(None)
        self._tiles.clear()

        items = self._scan()
        if not items:
            self._lbl.setText("🕘 Dřív stažené — zatím nic")
            return
        self._lbl.setText(f"🕘 Dřív stažené ({len(items)})")

        for idx, (path, title) in enumerate(items):
            self._grid.addWidget(self._make_tile(path, title), idx // self.COLS, idx % self.COLS)

        if self._worker is not None and self._worker.isRunning():
            self._worker.stop()
            self._worker.wait(1500)
        vids = [p for p, _t in items if Path(p).suffix.lower() in PLAYER_VIDEO_EXTS]
        if vids and self._folder:
            self._worker = _ThumbWorker(vids, self._folder / ".thumbs")
            self._worker.thumb_ready.connect(self._on_thumb)
            self._worker.start()

    def _make_tile(self, path, title):
        c = themes.get_colors()
        is_vid = Path(path).suffix.lower() in PLAYER_VIDEO_EXTS
        b = QToolButton()
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        b.setFixedSize(84, 72)
        b.setIconSize(QSize(76, 44))
        b.setText((title or Path(path).stem)[:11])
        b.setToolTip(f"{title}\n{path}\n(klik = přehrát)")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        if not is_vid:
            b.setText("🎵 " + (title or "")[:9])
        b.setStyleSheet(f"""
            QToolButton {{ background: rgba(0,0,0,110); color: {c['text_dim']};
                           border: 1px solid rgba(255,255,255,30); border-radius: 5px;
                           font-size: 8px; padding: 1px; }}
            QToolButton:hover {{ border-color: {c['accent']}; color: {c['text']}; }}
        """)
        b.clicked.connect(lambda _=False, p=path, t=title: self.play_requested.emit(p, t))
        self._tiles[os.path.normcase(path)] = b
        return b

    def _on_thumb(self, media, thumb):
        b = self._tiles.get(os.path.normcase(media))
        if b is None:
            return
        pix = QPixmap(thumb)
        if not pix.isNull():
            b.setIcon(QIcon(pix))

    def clear_history(self):
        """Vyčistí jen okno přehrávače a historii stažení v UI — soubory na disku zůstávají nedotčené."""
        max_ts = time.time()
        for path_str, _title in self._scan(ignore_cleared=True):
            try:
                ts = self._file_timestamp(Path(path_str))
                if ts > max_ts:
                    max_ts = ts
            except OSError:
                pass

        self._cleared_after = max_ts
        self.clear_player_requested.emit()
        self.shutdown()
        self.refresh()
        self.history_cleared.emit(self._cleared_after)
        self.log_requested.emit(
            "🧹 Přehrávač a historie zobrazených stažení vyčištěny (uložená videa na disku zůstala zachována)."
        )

    # Zpětně kompatibilní alias (nikdy už nemaže soubory z disku)
    delete_all = clear_history

    def shutdown(self):
        if self._worker is not None and self._worker.isRunning():
            self._worker.stop()
            self._worker.wait(2000)
