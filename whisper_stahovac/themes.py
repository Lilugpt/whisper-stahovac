# -*- coding: utf-8 -*-
"""
Barevná témata (20 motivů), cross-platform Qt stylesheet, generování fajfky ✓
a animované logo krásenky + ikona aplikace.
"""

from __future__ import annotations

import math as _math
import os
import random as _random
import tempfile
from typing import Dict

from PyQt6.QtCore import QPoint, QPointF, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QIcon, QPainter, QPen, QPixmap, QRadialGradient
from PyQt6.QtWidgets import QApplication, QWidget

THEMES: Dict[str, Dict[str, str]] = {
    "Ex Machina": {
        "bg": "#0a0a0a", "panel": "rgba(20, 20, 25, 180)", "panel_border": "rgba(100, 180, 200, 140)",
        "accent": "#7eb8c9", "accent_hover": "#9ed0e0", "text": "#ffffff", "text_dim": "#888888",
        "button": "rgba(100, 160, 180, 180)", "button_hover": "rgba(130, 190, 210, 200)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 60, 60, 200)",
        "input_bg": "rgba(20, 20, 25, 150)", "input_border": "rgba(80, 80, 80, 80)",
    },
    "Zlatá": {
        "bg": "#080600", "panel": "rgba(22, 18, 2, 180)", "panel_border": "rgba(200, 165, 40, 140)",
        "accent": "#c8a820", "accent_hover": "#e0c040", "text": "#fff8e0", "text_dim": "#998855",
        "button": "rgba(180, 145, 25, 180)", "button_hover": "rgba(210, 175, 45, 200)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 60, 60, 200)",
        "input_bg": "rgba(22, 18, 2, 150)", "input_border": "rgba(140, 110, 20, 80)",
    },
    "Zelená": {
        "bg": "#020a02", "panel": "rgba(10, 25, 10, 180)", "panel_border": "rgba(60, 180, 80, 140)",
        "accent": "#4caf50", "accent_hover": "#66bb6a", "text": "#e0ffe0", "text_dim": "#668866",
        "button": "rgba(60, 160, 70, 180)", "button_hover": "rgba(80, 190, 90, 200)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 60, 60, 200)",
        "input_bg": "rgba(10, 25, 10, 150)", "input_border": "rgba(60, 120, 60, 80)",
    },
    "Fialová": {
        "bg": "#080010", "panel": "rgba(20, 10, 35, 180)", "panel_border": "rgba(160, 80, 220, 140)",
        "accent": "#b06ee8", "accent_hover": "#c990f0", "text": "#f0e0ff", "text_dim": "#886699",
        "button": "rgba(140, 70, 200, 180)", "button_hover": "rgba(170, 100, 230, 200)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 60, 60, 200)",
        "input_bg": "rgba(20, 10, 35, 150)", "input_border": "rgba(120, 60, 160, 80)",
    },
    "Oranžová": {
        "bg": "#0a0500", "panel": "rgba(25, 15, 5, 180)", "panel_border": "rgba(220, 130, 40, 140)",
        "accent": "#e07820", "accent_hover": "#f09040", "text": "#fff0e0", "text_dim": "#997755",
        "button": "rgba(200, 110, 30, 180)", "button_hover": "rgba(230, 140, 50, 200)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 60, 60, 200)",
        "input_bg": "rgba(25, 15, 5, 150)", "input_border": "rgba(150, 90, 30, 80)",
    },
    "Červená": {
        "bg": "#0a0000", "panel": "rgba(25, 5, 5, 180)", "panel_border": "rgba(200, 50, 50, 140)",
        "accent": "#e04040", "accent_hover": "#f06060", "text": "#ffe0e0", "text_dim": "#996666",
        "button": "rgba(180, 40, 40, 180)", "button_hover": "rgba(210, 70, 70, 200)",
        "button_text": "#ffffff", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(220, 30, 30, 200)",
        "input_bg": "rgba(25, 5, 5, 150)", "input_border": "rgba(140, 40, 40, 80)",
    },
    "Růžová": {
        "bg": "#0a0008", "panel": "rgba(25, 5, 20, 180)", "panel_border": "rgba(220, 60, 160, 140)",
        "accent": "#e040a0", "accent_hover": "#f060c0", "text": "#ffe0f8", "text_dim": "#996688",
        "button": "rgba(200, 50, 140, 180)", "button_hover": "rgba(230, 80, 170, 200)",
        "button_text": "#ffffff", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 60, 60, 200)",
        "input_bg": "rgba(25, 5, 20, 150)", "input_border": "rgba(160, 40, 110, 80)",
    },
    "Led": {
        "bg": "#020508", "panel": "rgba(8, 15, 25, 180)", "panel_border": "rgba(160, 210, 240, 140)",
        "accent": "#a0d4f0", "accent_hover": "#c0e8ff", "text": "#e8f4ff", "text_dim": "#7799aa",
        "button": "rgba(100, 170, 210, 180)", "button_hover": "rgba(130, 200, 240, 200)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 60, 60, 200)",
        "input_bg": "rgba(8, 15, 25, 150)", "input_border": "rgba(100, 160, 200, 80)",
    },
    "Smaragd": {
        "bg": "#001008", "panel": "rgba(0, 22, 14, 180)", "panel_border": "rgba(40, 180, 120, 140)",
        "accent": "#20c080", "accent_hover": "#40e0a0", "text": "#d0fff0", "text_dim": "#559977",
        "button": "rgba(25, 160, 100, 180)", "button_hover": "rgba(40, 190, 130, 200)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 60, 60, 200)",
        "input_bg": "rgba(0, 22, 14, 150)", "input_border": "rgba(30, 130, 80, 80)",
    },
    "Ocel": {
        "bg": "#060606", "panel": "rgba(18, 18, 22, 180)", "panel_border": "rgba(150, 150, 170, 140)",
        "accent": "#a0a8b8", "accent_hover": "#c0c8d8", "text": "#e8eaf0", "text_dim": "#808090",
        "button": "rgba(100, 105, 120, 180)", "button_hover": "rgba(130, 135, 155, 200)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 60, 60, 200)",
        "input_bg": "rgba(18, 18, 22, 150)", "input_border": "rgba(100, 100, 120, 80)",
    },
    "Slunce": {
        "bg": "#080800", "panel": "rgba(20, 20, 0, 180)", "panel_border": "rgba(230, 200, 30, 140)",
        "accent": "#e8c820", "accent_hover": "#ffe040", "text": "#fffff0", "text_dim": "#aaaa55",
        "button": "rgba(210, 180, 20, 180)", "button_hover": "rgba(240, 210, 40, 200)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 60, 60, 200)",
        "input_bg": "rgba(20, 20, 0, 150)", "input_border": "rgba(160, 140, 20, 80)",
    },
    "Černá": {
        "bg": "#000000", "panel": "rgba(8, 8, 8, 220)", "panel_border": "rgba(60, 60, 60, 160)",
        "accent": "#505050", "accent_hover": "#707070", "text": "#cccccc", "text_dim": "#555555",
        "button": "rgba(50, 50, 50, 200)", "button_hover": "rgba(75, 75, 75, 220)",
        "button_text": "#ffffff", "danger": "rgba(60, 60, 60, 180)", "danger_hover": "rgba(180, 30, 30, 200)",
        "input_bg": "rgba(12, 12, 12, 180)", "input_border": "rgba(50, 50, 50, 100)",
    },
    "Neon": {
        "bg": "#000510", "panel": "rgba(0, 8, 20, 200)", "panel_border": "rgba(0, 255, 180, 160)",
        "accent": "#00ffb4", "accent_hover": "#40ffd0", "text": "#e0fff8", "text_dim": "#00aa77",
        "button": "rgba(0, 200, 140, 180)", "button_hover": "rgba(0, 230, 170, 210)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(200, 30, 60, 200)",
        "input_bg": "rgba(0, 10, 22, 160)", "input_border": "rgba(0, 180, 120, 80)",
    },
    "Cyber": {
        "bg": "#050008", "panel": "rgba(10, 0, 18, 200)", "panel_border": "rgba(255, 0, 200, 140)",
        "accent": "#ff00cc", "accent_hover": "#ff40e0", "text": "#ffe0ff", "text_dim": "#aa0088",
        "button": "rgba(200, 0, 160, 180)", "button_hover": "rgba(230, 30, 190, 210)",
        "button_text": "#ffffff", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(200, 30, 30, 200)",
        "input_bg": "rgba(10, 0, 18, 160)", "input_border": "rgba(180, 0, 140, 80)",
    },
    "Oceán": {
        "bg": "#000812", "panel": "rgba(0, 15, 30, 190)", "panel_border": "rgba(30, 130, 200, 150)",
        "accent": "#1e90ff", "accent_hover": "#40aaff", "text": "#e0f0ff", "text_dim": "#4477aa",
        "button": "rgba(20, 110, 190, 180)", "button_hover": "rgba(40, 140, 220, 210)",
        "button_text": "#ffffff", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 40, 40, 200)",
        "input_bg": "rgba(0, 15, 30, 160)", "input_border": "rgba(20, 100, 170, 80)",
    },
    "Lesní": {
        "bg": "#010802", "panel": "rgba(5, 18, 6, 190)", "panel_border": "rgba(50, 140, 60, 150)",
        "accent": "#3a8c40", "accent_hover": "#55b060", "text": "#d8f0d8", "text_dim": "#446644",
        "button": "rgba(40, 120, 50, 180)", "button_hover": "rgba(60, 150, 70, 210)",
        "button_text": "#ffffff", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 40, 40, 200)",
        "input_bg": "rgba(5, 18, 6, 160)", "input_border": "rgba(40, 110, 45, 80)",
    },
    "Vulkán": {
        "bg": "#0a0200", "panel": "rgba(20, 5, 0, 190)", "panel_border": "rgba(220, 80, 20, 150)",
        "accent": "#e05020", "accent_hover": "#ff7040", "text": "#fff0e8", "text_dim": "#aa6644",
        "button": "rgba(190, 60, 20, 180)", "button_hover": "rgba(220, 90, 40, 210)",
        "button_text": "#ffffff", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(200, 20, 20, 200)",
        "input_bg": "rgba(20, 5, 0, 160)", "input_border": "rgba(170, 55, 15, 80)",
    },
    "Ametyst": {
        "bg": "#060010", "panel": "rgba(12, 0, 25, 190)", "panel_border": "rgba(130, 60, 200, 150)",
        "accent": "#8840cc", "accent_hover": "#aa60ee", "text": "#f0e0ff", "text_dim": "#7744aa",
        "button": "rgba(110, 50, 180, 180)", "button_hover": "rgba(140, 80, 210, 210)",
        "button_text": "#ffffff", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 40, 40, 200)",
        "input_bg": "rgba(12, 0, 25, 160)", "input_border": "rgba(110, 50, 170, 80)",
    },
    "Písek": {
        "bg": "#080600", "panel": "rgba(20, 16, 4, 190)", "panel_border": "rgba(200, 170, 90, 150)",
        "accent": "#c8a060", "accent_hover": "#e0b878", "text": "#fff8e8", "text_dim": "#aa8855",
        "button": "rgba(180, 140, 70, 180)", "button_hover": "rgba(210, 170, 90, 210)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 40, 40, 200)",
        "input_bg": "rgba(20, 16, 4, 160)", "input_border": "rgba(160, 130, 60, 80)",
    },
    "Stříbro": {
        "bg": "#040404", "panel": "rgba(14, 14, 16, 190)", "panel_border": "rgba(180, 185, 195, 150)",
        "accent": "#c0c5d0", "accent_hover": "#dde2ee", "text": "#f0f2f8", "text_dim": "#909090",
        "button": "rgba(140, 145, 160, 180)", "button_hover": "rgba(170, 175, 195, 210)",
        "button_text": "#000000", "danger": "rgba(80, 80, 80, 180)", "danger_hover": "rgba(180, 40, 40, 200)",
        "input_bg": "rgba(14, 14, 16, 160)", "input_border": "rgba(130, 135, 150, 80)",
    },
}

CURRENT_THEME = "Zelená"
COLORS: Dict[str, str] = dict(THEMES[CURRENT_THEME])
_CHECKMARK_CACHE: Dict[str, str] = {}


def set_current_theme(name: str) -> Dict[str, str]:
    global CURRENT_THEME, COLORS
    if name in THEMES:
        CURRENT_THEME = name
        COLORS.clear()
        COLORS.update(THEMES[name])
    return COLORS


def get_colors(theme_name: str | None = None) -> Dict[str, str]:
    if theme_name and theme_name in THEMES:
        return THEMES[theme_name]
    return COLORS


def ensure_checkmark(accent_hex: str | None = None) -> str:
    """Nakreslí ✓ v barvě akcentu do temp PNG (název obsahuje hex barvy,
    takže se při změně tématu fajfka hned přebarví bez Qt cache)."""
    if QApplication.instance() is None:
        return ""
    hex_col = (accent_hex or COLORS["accent"]).strip()
    cached = _CHECKMARK_CACHE.get(hex_col)
    if cached and os.path.isfile(cached):
        return cached
    try:
        safe_tag = hex_col.lstrip("#").replace(" ", "_")
        path = os.path.join(tempfile.gettempdir(), f"whisper_stahovac_check_{safe_tag}.png")
        pix = QPixmap(18, 18)
        pix.fill(QColor(0, 0, 0, 0))
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(hex_col))
        pen.setWidth(3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPoint(4, 9), QPoint(7, 13))
        p.drawLine(QPoint(7, 13), QPoint(14, 5))
        p.end()
        if pix.save(path, "PNG"):
            _CHECKMARK_CACHE[hex_col] = path
            return path
    except Exception:
        pass
    return ""


def build_tooltip_stylesheet(colors: Dict[str, str] | None = None) -> str:
    c = colors or COLORS
    return (
        "QToolTip {"
        " background-color: #0f172a;"
        " color: #f8fafc;"
        f" border: 1px solid {c['accent']};"
        " border-radius: 5px;"
        " padding: 5px 9px;"
        " font-size: 12px;"
        " font-family: 'Segoe UI', 'Ubuntu', 'DejaVu Sans', sans-serif;"
        "}"
    )


def apply_global_tooltip_style(colors: Dict[str, str] | None = None) -> None:
    """Nastaví čitelný styl QToolTip globálně na QApplication (řeší černé tooltipy pod Fusion/Linux)."""
    app = QApplication.instance()
    if app is not None:
        app.setStyleSheet(build_tooltip_stylesheet(colors))


def build_stylesheet(colors: Dict[str, str] | None = None) -> str:
    c = colors or COLORS
    cm = ensure_checkmark(c["accent"])
    cm_css = f'image: url("{cm.replace(os.sep, "/")}");' if cm else ""
    mono = "'Consolas', 'DejaVu Sans Mono', 'Liberation Mono', monospace"
    return f"""
{build_tooltip_stylesheet(c)}
QWidget#whisperRoot {{ background-color: {c['bg']}; }}
QMainWindow {{ background-color: {c['bg']}; }}
QLabel {{ color: {c['text']}; background: transparent; }}
QLabel#dimLabel {{ color: {c['text_dim']}; }}
QPushButton {{ background-color: {c['button']}; color: {c['button_text']}; border: none; border-radius: 6px; padding: 8px 16px; font-weight: bold; font-size: 12px; }}
QPushButton:hover {{ background-color: {c['button_hover']}; }}
QPushButton:disabled {{ background-color: rgba(100, 100, 100, 150); color: #666666; }}
QPushButton#dangerButton {{ background-color: {c['danger']}; color: white; }}
QPushButton#dangerButton:hover {{ background-color: {c['danger_hover']}; }}
QPushButton#grayButton {{ background-color: rgba(80, 80, 80, 200); color: white; }}
QPushButton#grayButton:hover {{ background-color: rgba(100, 100, 100, 220); }}
QComboBox {{ background-color: {c['input_bg']}; color: {c['text']}; border: 1px solid {c['input_border']}; border-radius: 6px; padding: 6px 12px; min-width: 90px; }}
QComboBox:hover {{ border-color: {c['accent']}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{ background-color: #1a1a1f; color: {c['text']}; selection-background-color: {c['accent']}; selection-color: black; }}
QCheckBox {{ color: {c['text']}; spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 3px; border: 2px solid {c['text_dim']}; background: transparent; }}
QCheckBox::indicator:checked {{ background: rgba(255,255,255,18); border: 2px solid {c['accent']}; {cm_css} }}
QCheckBox::indicator:hover {{ border-color: {c['accent']}; }}
QLineEdit {{ background-color: {c['input_bg']}; color: {c['text']}; border: 1px solid rgba(100, 180, 200, 100); border-radius: 6px; padding: 8px 12px; }}
QLineEdit:hover {{ border-color: {c['accent']}; }}
QLineEdit:focus {{ border-color: {c['accent_hover']}; border-width: 2px; }}
QTextEdit {{ background-color: rgba(15, 15, 20, 100); color: {c['text']}; border: 1px solid rgba(100, 180, 200, 100); border-radius: 6px; padding: 8px; }}
QTextEdit:hover {{ border-color: {c['accent']}; }}
QListWidget {{ background-color: rgba(15, 15, 20, 115); color: {c['text']}; border: 1px solid rgba(100, 180, 200, 100); border-radius: 6px; padding: 4px; outline: none; }}
QListWidget:hover {{ border-color: {c['accent']}; }}
QListWidget::item {{ padding: 3px 6px; border-radius: 4px; }}
QListWidget::item:selected {{ background-color: {c['accent']}; color: #000000; font-weight: bold; }}
QListWidget::item:hover:!selected {{ background-color: rgba(255, 255, 255, 18); }}
QListWidget QScrollBar:vertical {{ background: transparent; width: 6px; }}
QListWidget QScrollBar::handle:vertical {{ background: rgba(255, 255, 255, 80); border-radius: 3px; min-height: 18px; }}
QListWidget QScrollBar::add-line:vertical, QListWidget QScrollBar::sub-line:vertical {{ height: 0px; }}
QFrame#glassPanel {{ background-color: rgba(15, 15, 20, 125); border: 2px solid {c['panel_border']}; border-radius: 12px; }}
QLabel#logLabel {{ color: {c['text']}; background: transparent; font-family: {mono}; font-size: 11px; }}
QTextEdit#logText {{ background: transparent; color: {c['text']}; border: none; font-family: {mono}; font-size: 13px; line-height: 1.4; padding: 8px; }}
QTextEdit#logText QScrollBar:vertical {{ background: transparent; width: 6px; }}
QTextEdit#logText QScrollBar::handle:vertical {{ background: rgba(255, 255, 255, 80); border-radius: 3px; min-height: 20px; }}
QTextEdit#logText QScrollBar::add-line:vertical, QTextEdit#logText QScrollBar::sub-line:vertical {{ height: 0px; }}
"""


def _mimosa_filaments():
    rng = _random.Random(42)
    num = 52
    items = []
    for i in range(num):
        angle = 2 * _math.pi * i / num
        length = rng.uniform(0.30, 0.48)
        bend = rng.uniform(-0.12, 0.12)
        tip_size = rng.uniform(0.025, 0.045)
        items.append((angle, length, bend, tip_size))
    return items


def render_app_icon_pixmap(size: int = 256) -> QPixmap:
    """Vyrenderuje ikonu aplikace s tmavým medailonem a květem krásenky."""
    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    cx, cy = size / 2.0, size / 2.0
    bg_r = size * 0.46
    bg_grad = QRadialGradient(cx, cy, bg_r)
    bg_grad.setColorAt(0.0, QColor(24, 34, 28))
    bg_grad.setColorAt(0.78, QColor(8, 16, 12))
    bg_grad.setColorAt(1.0, QColor(4, 10, 6))
    p.setBrush(QBrush(bg_grad))
    border_pen = QPen(QColor(76, 175, 80, 210))
    border_pen.setWidthF(max(2.0, size * 0.03))
    p.setPen(border_pen)
    p.drawEllipse(QPointF(cx, cy), bg_r, bg_r)

    R = size * 0.39
    c_fil = QColor(220, 100, 160)
    c_tip = QColor(255, 205, 232)
    c_ctr = QColor(235, 145, 195)
    for angle, length, bend, tip_size in _mimosa_filaments():
        fil_len = R * length * 2.0
        pen = QPen(c_fil)
        pen.setWidthF(max(1.2, size * 0.012))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        ex = cx + _math.cos(angle + bend * 0.5) * fil_len
        ey = cy + _math.sin(angle + bend * 0.5) * fil_len
        p.drawLine(QPointF(cx, cy), QPointF(ex, ey))

        tip_r = R * tip_size * 1.9
        p.setBrush(QBrush(c_tip))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(ex, ey), tip_r, tip_r)

    p.setBrush(QBrush(c_ctr))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QPointF(cx, cy), R * 0.24, R * 0.24)
    p.end()
    return pix


def load_app_icon(assets_dir=None) -> QIcon:
    if assets_dir is not None:
        png = assets_dir / "app_icon.png"
        if png.is_file():
            ic = QIcon(str(png))
            if not ic.isNull():
                return ic
    if QApplication.instance() is not None:
        return QIcon(render_app_icon_pixmap(128))
    return QIcon()


class MimosaLogo(QWidget):
    """Animované logo kytičky krásenky (pulzuje při stahování/přepisu)."""

    COLOR_CENTER = QColor(220, 130, 180)
    COLOR_FILAMENT = QColor(220, 100, 160)
    COLOR_TIP = QColor(255, 200, 230)
    COLOR_GLOW = QColor(240, 160, 200)

    def __init__(self, size_px: int = 56, parent=None):
        super().__init__(parent)
        self.setFixedSize(size_px, size_px)
        self._size = size_px
        self._pulsing = False
        self._pulse_val = 0.0
        self._pulse_dir = 1.0
        self._filaments = _mimosa_filaments()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def set_pulsing(self, active: bool):
        self._pulsing = active
        if active and not self._timer.isActive():
            self._timer.start(40)
        elif not active and self._pulse_val <= 0.0:
            self._timer.stop()

    @property
    def pulsing(self) -> bool:
        return self._pulsing

    def _tick(self):
        if self._pulsing:
            self._pulse_val += 0.04 * self._pulse_dir
            if self._pulse_val >= 1.0:
                self._pulse_val = 1.0
                self._pulse_dir = -1.0
            elif self._pulse_val <= 0.0:
                self._pulse_val = 0.0
                self._pulse_dir = 1.0
        else:
            if self._pulse_val > 0.0:
                self._pulse_val = max(0.0, self._pulse_val - 0.03)
            else:
                self._timer.stop()
                return
        self.update()

    def mousePressEvent(self, e):
        e.ignore()

    def mouseReleaseEvent(self, e):
        e.ignore()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        R = min(w, h) / 2.0 - 2.0
        pv = self._pulse_val

        if pv > 0.05:
            glow_r = R * (1.0 + pv * 0.18)
            grad = QRadialGradient(cx, cy, glow_r)
            grad.setColorAt(0.0, QColor(240, 160, 200, int(30 + pv * 60)))
            grad.setColorAt(0.6, QColor(240, 160, 200, int(pv * 15)))
            grad.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(QBrush(grad))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy), glow_r, glow_r)

        for angle, length, bend, tip_size in self._filaments:
            fil_len = R * length
            fr = int(self.COLOR_FILAMENT.red() + pv * (255 - self.COLOR_FILAMENT.red()) * 0.5)
            fg = int(self.COLOR_FILAMENT.green() + pv * (255 - self.COLOR_FILAMENT.green()) * 0.5)
            fb = int(self.COLOR_FILAMENT.blue() + pv * (255 - self.COLOR_FILAMENT.blue()) * 0.4)
            pen = QPen(QColor(fr, fg, fb))
            pen.setWidthF(0.9 + pv * 0.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)

            ex = cx + _math.cos(angle + bend * 0.5) * fil_len
            ey = cy + _math.sin(angle + bend * 0.5) * fil_len
            p.drawLine(QPointF(cx, cy), QPointF(ex, ey))

            tip_r = R * tip_size * (1.0 + pv * 0.3)
            tr = int(self.COLOR_TIP.red() + pv * (255 - self.COLOR_TIP.red()) * 0.3)
            tg = int(self.COLOR_TIP.green() + pv * (255 - self.COLOR_TIP.green()) * 0.3)
            tb = int(self.COLOR_TIP.blue() + pv * (255 - self.COLOR_TIP.blue()) * 0.2)
            p.setBrush(QBrush(QColor(tr, tg, tb)))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(ex, ey), tip_r, tip_r)

        cr = min(255, int(self.COLOR_CENTER.red() + pv * 40))
        cg = min(255, int(self.COLOR_CENTER.green() + pv * 30))
        cb = min(255, int(self.COLOR_CENTER.blue() + pv * 50))
        p.setBrush(QBrush(QColor(cr, cg, cb)))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), R * 0.12, R * 0.12)
        p.end()
