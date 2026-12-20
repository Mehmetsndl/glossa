"""Koyu tema, renkler ve program simgesi."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

BG = "#101014"
SIDEBAR = "#0c0c0f"
CARD = "#18181c"
CARD_2 = "#202024"
HOVER = "#2a2a30"
BORDER = "#2a2a2f"
TEXT = "#ffffff"
TEXT_2 = "#e6e6ea"
MUTED = "#a2a2ab"
ACCENT = "#2f8cff"
ACCENT_HOVER = "#55a2ff"
GREEN = "#3ecf8e"
AMBER = "#f5b545"
RED = "#ff5b5b"
BLUE = "#6cb6ff"
MONO = '"Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace'

CHECK = (Path(__file__).parent / "assets" / "check.svg").as_posix()
ARROW_UP = (Path(__file__).parent / "assets" / "up.svg").as_posix()
ARROW_DOWN = (Path(__file__).parent / "assets" / "down.svg").as_posix()

QSS = f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans", sans-serif; font-size: 13px; color: {TEXT_2}; }}
QMainWindow, QWidget#root {{ background: {BG}; }}
QWidget#sidebar {{ background: {SIDEBAR}; }}
QLabel#appTitle {{ font-size: 18px; font-weight: 800; color: {TEXT}; }}
QLabel#appSub {{ color: {MUTED}; font-size: 11px; }}
QPushButton#nav {{
    text-align: left; padding: 10px 12px; border: none; border-radius: 10px;
    color: {MUTED}; font-size: 13px; font-weight: 600; background: transparent;
}}
QPushButton#nav:hover {{ color: {TEXT}; background: {CARD}; }}
QPushButton#nav:checked {{ color: {TEXT}; background: {HOVER}; }}
QLabel#pageTitle {{ font-size: 26px; font-weight: 800; color: {TEXT}; }}
QLabel#pageSub {{ color: {MUTED}; font-size: 13px; }}
QLabel#railTitle {{ font-size: 17px; font-weight: 700; color: {TEXT}; }}
QLabel#cardTitle {{ font-size: 15px; font-weight: 700; color: {TEXT}; }}
QLabel#heroTitle {{ font-size: 34px; font-weight: 800; color: {TEXT}; background: transparent; }}
QLabel#heroSub {{ font-size: 14px; color: #d8d8de; background: transparent; }}
QLabel#heroEyebrow {{ font-size: 11px; font-weight: 800; letter-spacing: 1.5px; color: {TEXT}; background: transparent; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#small {{ color: {MUTED}; font-size: 11px; }}
QLabel#bigName {{ font-size: 26px; font-weight: 800; color: {TEXT}; }}
QLabel#mono {{ font-family: {MONO}; font-size: 12px; color: {MUTED}; }}
QLabel#stat {{ font-size: 22px; font-weight: 800; color: {TEXT}; }}
QFrame#card {{ background: {CARD}; border: none; border-radius: 14px; }}
QFrame#card[recommended="true"] {{ background: #1a2230; border: 1px solid #2f5f9e; }}
QFrame#card[locked="true"] {{ background: #141417; }}
QFrame#chip {{ background: {CARD_2}; border: none; border-radius: 8px; }}
QLabel#pill {{ font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 6px; background: {CARD_2}; }}
QPushButton {{
    background: {CARD_2}; border: none; border-radius: 8px; padding: 9px 18px; font-weight: 600; color: {TEXT};
}}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: #1c1c20; }}
QPushButton:disabled {{ color: #5e5e66; background: #17171a; }}
QPushButton#primary {{ background: {ACCENT}; color: white; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background: #22344d; color: #7f93ad; }}
QPushButton#white {{ background: #ffffff; color: #101014; font-weight: 700; padding: 11px 26px; }}
QPushButton#white:hover {{ background: #e4e4e8; }}
QPushButton#glass {{ background: rgba(255,255,255,0.14); color: white; padding: 11px 22px; }}
QPushButton#glass:hover {{ background: rgba(255,255,255,0.24); }}
QPushButton#danger {{ background: transparent; border: 1px solid #4a2a2c; color: {RED}; }}
QPushButton#danger:hover {{ background: #2a1517; }}
QPushButton#link {{ background: transparent; border: none; color: {BLUE}; padding: 2px 0; text-align: left; }}
QPushButton#link:hover {{ text-decoration: underline; }}
QPushButton#back {{ background: transparent; color: {MUTED}; padding: 4px 0; text-align: left; }}
QPushButton#back:hover {{ color: {TEXT}; }}
QPushButton#seg {{ border-radius: 0; padding: 7px 14px; }}
QPushButton#seg:checked {{ background: {ACCENT}; color: white; }}
QLineEdit, QComboBox, QSpinBox, QFontComboBox {{
    background: {CARD_2}; border: 1px solid transparent; border-radius: 8px; padding: 8px 11px; color: {TEXT};
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {ACCENT}; }}
QLineEdit#search {{ border-radius: 19px; padding: 9px 16px 9px 16px; min-width: 260px; background: {CARD}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({ARROW_DOWN}); width: 12px; height: 12px; }}
QSpinBox {{ padding-right: 30px; }}
QSpinBox::up-button, QSpinBox::down-button {{ subcontrol-origin: border; width: 26px; border: none; border-left: 1px solid {BORDER}; background: transparent; }}
QSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: 8px; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: 8px; border-top: 1px solid {BORDER}; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {HOVER}; }}
QSpinBox::up-arrow {{ image: url({ARROW_UP}); width: 10px; height: 10px; }}
QSpinBox::down-arrow {{ image: url({ARROW_DOWN}); width: 10px; height: 10px; }}
QSpinBox::up-arrow:disabled, QSpinBox::down-arrow:disabled {{ image: none; }}
QComboBox QAbstractItemView {{ background: {CARD_2}; border: 1px solid {BORDER}; selection-background-color: {HOVER}; outline: none; }}
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ background: {CARD}; border-radius: 10px; margin: 0 0 6px 0; }}
QListWidget::item:selected {{ background: {HOVER}; }}
QCheckBox {{ spacing: 9px; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border-radius: 5px; border: 1px solid #4a4a52; background: {CARD_2}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url({CHECK}); }}
QCheckBox::indicator:disabled {{ background: {BG}; border-color: #2a2a2f; }}
QRadioButton {{ spacing: 8px; margin-right: 18px; }}
QRadioButton::indicator {{ width: 16px; height: 16px; border-radius: 8px; border: 1px solid #4a4a52; background: {CARD_2}; }}
QRadioButton::indicator:checked {{ border: 1px solid {ACCENT};
    background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 {ACCENT}, stop:0.45 {ACCENT}, stop:0.55 {CARD_2}, stop:1 {CARD_2}); }}
QSlider::groove:horizontal {{ height: 4px; background: {HOVER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QProgressBar {{ background: {CARD_2}; border: none; border-radius: 3px; height: 6px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QPlainTextEdit, QTextEdit {{ background: {CARD}; border: none; border-radius: 12px; padding: 10px;
    font-family: {MONO}; font-size: 12px; }}
QTextEdit#notes {{ font-family: "Segoe UI", sans-serif; font-size: 13px; background: {CARD_2}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #34343a; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #34343a; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QToolTip {{ background: {CARD_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; border-radius: 6px; }}
QMessageBox, QDialog {{ background: {CARD}; }}
QMenu {{ background: {CARD_2}; border: 1px solid {BORDER}; padding: 6px; border-radius: 10px; }}
QMenu::item {{ padding: 7px 20px; border-radius: 6px; }}
QMenu::item:selected {{ background: {HOVER}; }}
QLabel#toast {{ background: #26262c; color: white; border-radius: 12px; padding: 12px 18px; font-weight: 600; }}
"""


# Glossa logosu: 5x5 piksellik bir G; sağdaki mavi piksel yanıp sönen imleç gibi.
PIXEL_G = [(0, 1), (0, 2), (0, 3), (1, 0), (2, 0), (2, 2), (2, 3), (3, 0), (3, 4), (4, 1), (4, 2), (4, 3)]
PIXEL_ACCENT = (2, 4)
LOGO_BG = "#16161a"
LOGO_FG = "#ffffff"
LOGO_ACCENT = "#2f8cff"


def draw_pixel_g(p: QPainter, rect: QRectF, background: bool = True, radius: float = 0.23) -> None:
    """Logoyu verilen kareye çizer. Küçük boyutlarda pikseller arasında boşluk bırakmaz."""
    size = min(rect.width(), rect.height())
    x0 = rect.x() + (rect.width() - size) / 2
    y0 = rect.y() + (rect.height() - size) / 2
    p.save()
    p.setRenderHint(QPainter.Antialiasing, size >= 40)
    p.setPen(Qt.NoPen)
    if background:
        p.setBrush(QColor(LOGO_BG))
        rr = size * (radius if size >= 40 else 0.18)
        p.drawRoundedRect(QRectF(x0, y0, size, size), rr, rr)
    if size >= 40:
        grid = size * 0.56                  # G'nin kapladığı alan
        cell = grid / 5
        gap = cell * 0.14
    else:                                   # küçük simgeler: ekran piksellerine hizala, net görünsün
        cell = max(2, int(size * 0.72 / 5))
        grid = cell * 5
        gap = 0
    gx, gy = x0 + round((size - grid) / 2), y0 + round((size - grid) / 2)
    corner = cell * 0.18 if size >= 40 else 0
    for (r, c) in PIXEL_G + [PIXEL_ACCENT]:
        p.setBrush(QColor(LOGO_ACCENT if (r, c) == PIXEL_ACCENT else LOGO_FG))
        p.drawRoundedRect(QRectF(gx + c * cell + gap / 2, gy + r * cell + gap / 2, cell - gap, cell - gap),
                          corner, corner)
    p.restore()


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        draw_pixel_g(p, QRectF(0, 0, size, size))
        p.end()
        icon.addPixmap(pm)
    return icon


def logo_svg(size: int = 256) -> str:
    """Logonun SVG hali (web sayfası, depo, belgeler için)."""
    grid = size * 0.56
    cell = grid / 5
    gap = cell * 0.14
    o = (size - grid) / 2
    rects = []
    for (r, c) in PIXEL_G + [PIXEL_ACCENT]:
        fill = LOGO_ACCENT if (r, c) == PIXEL_ACCENT else LOGO_FG
        rects.append(f'<rect x="{o + c * cell + gap / 2:.2f}" y="{o + r * cell + gap / 2:.2f}" '
                     f'width="{cell - gap:.2f}" height="{cell - gap:.2f}" rx="{cell * 0.18:.2f}" fill="{fill}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">'
            f'<rect width="{size}" height="{size}" rx="{size * 0.23:.1f}" fill="{LOGO_BG}"/>' + "".join(rects) + "</svg>")


QSS += """
QFrame#actionCard { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1a2233, stop:1 #16161c);
    border: 1px solid #2a3550; border-radius: 16px; }
QLabel#actionTitle { color: #ffffff; font-size: 22px; font-weight: 800; }
QPushButton#bigPrimary { background: #2f8cff; color: #ffffff; border: none; border-radius: 12px;
    padding: 16px 28px; font-size: 16px; font-weight: 800; }
QPushButton#bigPrimary:hover { background: #55a2ff; }
QPushButton#bigPrimary:disabled { background: #24324a; color: #8a96ad; }
QFrame#updateBar { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1d5fd1, stop:1 #2f8cff); border: none; }
QLabel#updateText { color: #ffffff; font-size: 13px; }
QPushButton#updateGo { background: #ffffff; color: #0d2a5c; border: none; border-radius: 8px; padding: 6px 14px; font-weight: 700; }
QPushButton#updateGo:hover { background: #e6efff; }
QPushButton#updateGhost { background: transparent; color: #ffffff; border: 1px solid rgba(255,255,255,0.35); border-radius: 8px; padding: 6px 12px; }
QPushButton#updateGhost:hover { background: rgba(255,255,255,0.12); }
QPushButton#devLink { background: transparent; border: 1px solid transparent; border-radius: 9px; padding: 0; }
QPushButton#devLink:hover { background: #1c1c22; border-color: #2a2a2f; }
"""


def dark_title_bar(widget) -> None:
    """Windows 10/11'de pencere başlığını da koyu yapar.
"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        val = ctypes.c_int(1)
        for attr in (20, 19):   # DWMWA_USE_IMMERSIVE_DARK_MODE (yeni / eski)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
    except Exception:  # noqa: BLE001
        pass
