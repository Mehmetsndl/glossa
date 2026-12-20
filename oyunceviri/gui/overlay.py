"""Ekran çevirisi (OCR) - Qt katmanı.

- Overlay        : oyunun üstünde duran, tıklamaları oyuna geçiren, ekran görüntüsüne
                   girmeyen şeffaf pencere. Çeviriyi orijinal yazının yerine, aynı hizada,
                   orijinal yazının rengi ve zeminiyle çizer.
- RegionSelector : fareyle bölge seçtirir (altyazı, olay kaydı, görev listesi...).
- OcrController  : bölgeleri izleyen arka plan işçisi, kısayollar ve çizim.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPen, QScreen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from ..modes.ocr.layout import MODE_NAMES, Placed, place_blocks
from ..modes.ocr.pipeline import Pipeline, Region, Result, load_regions, save_regions

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011


def physical_rect(screen: QScreen) -> tuple[int, int, int, int]:
    """Qt ekranının fiziksel piksel karşılığı (left, top, width, height) - mss ile aynı sistem."""
    g = screen.geometry()
    dpr = screen.devicePixelRatio()
    w, h = round(g.width() * dpr), round(g.height() * dpr)
    try:
        import mss
        with mss.mss() as sct:
            mons = sct.monitors[1:]
        same = [m for m in mons if abs(m["width"] - w) <= 2 and abs(m["height"] - h) <= 2]
        if same:
            tx, ty = g.x() * dpr, g.y() * dpr
            m = min(same, key=lambda m: abs(m["left"] - tx) + abs(m["top"] - ty))
            return m["left"], m["top"], m["width"], m["height"]
    except Exception:  # noqa: BLE001
        pass
    return round(g.x() * dpr), round(g.y() * dpr), w, h


DEFAULT_STYLE = {"gorunum": "oyun", "saydamlik": 1.0, "yazi_tipi": "Segoe UI", "kalin": False, "olcek": 1.0}


class Overlay(QWidget):
    def __init__(self, screen: QScreen, style: dict | None = None, phys: tuple[int, int, int, int] | None = None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.screen_ = screen
        self.dpr = screen.devicePixelRatio()
        self.phys = phys or physical_rect(screen)
        self.setGeometry(screen.geometry())
        self.style = dict(DEFAULT_STYLE, **(style or {}))
        self.layers: dict[str, list[Placed]] = {}
        self.message = ""
        self.capture_safe = False
        self._fm: dict[tuple, QFontMetricsF] = {}
        self._msg_timer = QTimer(self, singleShot=True, timeout=self._clear_message)
        self._win_done = False

    # ---------------------------------------------------------------- Windows ayarları
    def showEvent(self, e):
        super().showEvent(e)
        if sys.platform == "win32" and not self._win_done:
            self._win_done = True
            try:
                hwnd = int(self.winId())
                u = ctypes.windll.user32
                style = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
                u.SetWindowLongW(hwnd, GWL_EXSTYLE,
                                 style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
                self.capture_safe = bool(u.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
            except Exception:  # noqa: BLE001
                self.capture_safe = False
        self._keep_top = getattr(self, "_keep_top", None) or QTimer(self, interval=2000, timeout=self._raise)
        self._keep_top.start()

    def _raise(self):
        if sys.platform == "win32":
            try:   # odağı çalmadan en üste
                ctypes.windll.user32.SetWindowPos(int(self.winId()), -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
            except Exception:  # noqa: BLE001
                pass

    # ---------------------------------------------------------------- ölçü / koordinat
    def make_font(self, px_phys: float) -> QFont:
        f = QFont(self.style["yazi_tipi"])
        f.setPixelSize(max(6, round(px_phys / self.dpr)))
        f.setBold(bool(self.style.get("kalin")))
        f.setHintingPreference(QFont.PreferNoHinting)
        return f

    def _metrics(self, px_phys: float) -> QFontMetricsF:
        key = (self.style["yazi_tipi"], bool(self.style.get("kalin")), max(6, round(px_phys / self.dpr)))
        fm = self._fm.get(key)
        if fm is None:
            fm = self._fm[key] = QFontMetricsF(self.make_font(px_phys))
        return fm

    def measure(self, text: str, px_phys: float) -> float:
        return self._metrics(px_phys).horizontalAdvance(text) * self.dpr

    def local(self, x: float, y: float) -> QPointF:
        return QPointF((x - self.phys[0]) / self.dpr, (y - self.phys[1]) / self.dpr)

    def bounds(self) -> tuple[float, float, float, float]:
        l, t, w, h = self.phys
        return (l, t, l + w, t + h)

    # ---------------------------------------------------------------- katmanlar
    def set_layer(self, key: str, items: list[Placed]) -> None:
        self.layers[key] = items
        self.update()

    def clear_layer(self, key: str) -> None:
        if self.layers.pop(key, None) is not None:
            self.update()

    def clear_all(self) -> None:
        self.layers.clear()
        self.update()

    def flash(self, text: str, ms: int = 2500) -> None:
        self.message = text
        self._msg_timer.start(ms)
        self.update()

    def _clear_message(self):
        self.message = ""
        self.update()

    # ---------------------------------------------------------------- çizim
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        for items in self.layers.values():
            for pl in items:
                self._draw(p, pl)
        if self.message:
            self._draw_message(p)
        p.end()

    def _colors(self, pl: Placed) -> tuple[QColor, QColor]:
        alpha = int(255 * float(self.style.get("saydamlik", 1.0)))
        if self.style.get("gorunum") == "kutu":
            return QColor(255, 255, 255), QColor(14, 16, 20, alpha)
        return QColor(*pl.fg), QColor(*pl.bg, alpha)

    def _draw(self, p: QPainter, pl: Placed) -> None:
        fg, bg = self._colors(pl)
        x0, y0, x1, y1 = pl.rect
        tl, br = self.local(x0, y0), self.local(x1, y1)
        rect = QRectF(tl, br)
        radius = max(2.0, min(8.0, rect.height() * 0.12))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, radius, radius)
        f = self.make_font(pl.px)
        p.setFont(f)
        fm = self._metrics(pl.px)
        lh_local = (pl.line_h or pl.px * 1.15) / self.dpr
        # zemin açıksa gölge koyu, koyuysa daha koyu gölge: yazı her zeminde okunur
        lum = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
        shadow = QColor(0, 0, 0, 150) if lum < 140 else QColor(255, 255, 255, 110)
        for x, y, t in pl.lines:
            pt = self.local(x, y)
            baseline = pt.y() + (lh_local - fm.height()) / 2 + fm.ascent()
            p.setPen(QPen(shadow))
            p.drawText(QPointF(pt.x() + 1, baseline + 1), t)
            p.setPen(QPen(fg))
            p.drawText(QPointF(pt.x(), baseline), t)

    def _draw_message(self, p: QPainter) -> None:
        f = QFont(self.style["yazi_tipi"])
        f.setPixelSize(16)
        f.setBold(True)
        p.setFont(f)
        fm = QFontMetricsF(f)
        w = fm.horizontalAdvance(self.message) + 32
        r = QRectF((self.width() - w) / 2, 24, w, fm.height() + 16)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(16, 18, 24, 225))
        p.drawRoundedRect(r, 10, 10)
        p.setPen(QColor(255, 255, 255))
        p.drawText(r, Qt.AlignCenter, self.message)


class RegionSelector(QWidget):
    """Tam ekran, yarı karartılmış seçim katmanı. Bitince done(rect | None) yayınlar."""

    done = Signal(object)

    def __init__(self, screen: QScreen, phys: tuple[int, int, int, int], existing: list[Region]):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setCursor(Qt.CrossCursor)
        self.setGeometry(screen.geometry())
        self.dpr = screen.devicePixelRatio()
        self.phys = phys
        self.existing = existing
        self.start: QPointF | None = None
        self.cur: QPointF | None = None
        self._finished = False

    def showEvent(self, e):
        super().showEvent(e)
        self.activateWindow()
        self.raise_()
        self.setFocus()

    def _to_phys(self, pt: QPointF) -> tuple[int, int]:
        return round(self.phys[0] + pt.x() * self.dpr), round(self.phys[1] + pt.y() * self.dpr)

    def _to_local(self, x: float, y: float) -> QPointF:
        return QPointF((x - self.phys[0]) / self.dpr, (y - self.phys[1]) / self.dpr)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(8, 10, 14, 120))
        f = QFont("Segoe UI")
        f.setPixelSize(15)
        p.setFont(f)
        for r in self.existing:
            rr = QRectF(self._to_local(r.rect[0], r.rect[1]), self._to_local(r.rect[2], r.rect[3]))
            p.setPen(QPen(QColor(255, 255, 255, 120), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(rr, 4, 4)
            p.setPen(QColor(255, 255, 255, 170))
            p.drawText(rr.topLeft() + QPointF(6, -6), r.name)
        if self.start and self.cur:
            sel = QRectF(self.start, self.cur).normalized()
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            p.fillRect(sel, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.fillRect(sel, QColor(80, 200, 255, 28))
            p.setPen(QPen(QColor(90, 200, 255), 2))
            p.drawRoundedRect(sel, 4, 4)
        tf = QFont("Segoe UI")
        tf.setPixelSize(20)
        tf.setBold(True)
        p.setFont(tf)
        msg = "Çevrilecek alanı fareyle seç    ·    Esc: iptal"
        fm = QFontMetricsF(tf)
        w = fm.horizontalAdvance(msg) + 40
        box = QRectF((self.width() - w) / 2, 40, w, fm.height() + 20)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(16, 18, 24, 235))
        p.drawRoundedRect(box, 12, 12)
        p.setPen(QColor(255, 255, 255))
        p.drawText(box, Qt.AlignCenter, msg)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.start = self.cur = e.position()
            self.update()
        elif e.button() == Qt.RightButton:
            self._finish(None)

    def mouseMoveEvent(self, e):
        if self.start:
            self.cur = e.position()
            self.update()

    def mouseReleaseEvent(self, e):
        if not self.start or e.button() != Qt.LeftButton:
            return
        sel = QRectF(self.start, e.position()).normalized()
        if sel.width() < 16 or sel.height() < 10:
            self.start = self.cur = None
            self.update()
            return
        x0, y0 = self._to_phys(sel.topLeft())
        x1, y1 = self._to_phys(sel.bottomRight())
        self._finish((x0, y0, x1, y1))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._finish(None)

    def _finish(self, rect):
        if self._finished:
            return
        self._finished = True
        self.done.emit(rect)
        self.close()


class HotkeyBridge(QObject):
    """pynput global kısayollarını Qt sinyaline çevirir (oyun odaktayken de çalışır)."""

    triggered = Signal(str)

    def __init__(self):
        super().__init__()
        self._hk = None

    def start(self, mapping: dict[str, str]) -> str:
        self.stop()
        try:
            from pynput import keyboard
            self._hk = keyboard.GlobalHotKeys(
                {combo: (lambda c=cmd: self.triggered.emit(c)) for combo, cmd in mapping.items() if combo})
            self._hk.start()
            return ""
        except Exception as e:  # noqa: BLE001
            self._hk = None
            return str(e)

    def stop(self) -> None:
        if self._hk:
            try:
                self._hk.stop()
            except Exception:  # noqa: BLE001
                pass
        self._hk = None


def hotkey_label(combo: str) -> str:
    return combo.replace("<", "").replace(">", "").replace("ctrl", "Ctrl").replace("alt", "Alt") \
        .replace("shift", "Shift").upper().replace("CTRL", "Ctrl").replace("ALT", "Alt").replace("SHIFT", "Shift")


MENU_QSS = """
QFrame#ig { background: rgba(18,19,21,246); border: 1px solid #2c2e33; border-radius: 6px; }
QFrame#ig * { font-family: "Segoe UI", sans-serif; font-size: 12px; color: #e6e2da; }
QLabel#igTitle { font-size: 12px; font-weight: 600; letter-spacing: 1px; color: #e0a63b; }
QLabel#igMuted { color: #8a877f; font-size: 11px; }
QLabel#igSec { color: #8a877f; font-size: 10px; letter-spacing: 1px; padding-top: 6px; }
QLabel#igKey { font-family: "Cascadia Mono", Consolas, monospace; font-size: 11px; color: #8a877f; }
QFrame#igLine { background: #26282c; max-height: 1px; min-height: 1px; border: none; }
QPushButton#ig { background: transparent; border: none; border-radius: 3px; padding: 6px 8px; text-align: left; }
QPushButton#ig:hover, QPushButton#ig:focus { background: #23252a; }
QPushButton#igSmall { background: #1d1f23; border: 1px solid #2c2e33; border-radius: 3px; padding: 3px 9px; min-width: 18px; }
QPushButton#igSmall:hover { border-color: #e0a63b; }
QPushButton#igSmall:checked, QPushButton#igSmall:checked:hover, QPushButton#igSmall:checked:focus,
QPushButton#igSmall:checked:pressed { background-color: #e0a63b; color: #15120c; border: 1px solid #e0a63b; }
QPushButton#igSmall:focus { outline: none; }
QPushButton#igClose { background: transparent; border: none; color: #8a877f; font-size: 15px; padding: 0 4px; }
QPushButton#igClose:hover { color: #e6e2da; }
QComboBox { background: #1d1f23; border: 1px solid #2c2e33; border-radius: 3px; padding: 2px 6px; }
QComboBox QAbstractItemView { background: #1d1f23; border: 1px solid #2c2e33; selection-background-color: #3a3320; }
QCheckBox::indicator { width: 13px; height: 13px; border: 1px solid #4a4c52; border-radius: 2px; background: #121315; }
QCheckBox::indicator:checked { background: #e0a63b; border-color: #e0a63b; image: url(%s); }
""" % (Path(__file__).parent / "assets" / "check.svg").as_posix()


class InGameMenu(QWidget):
    """Oyunun içinde kısayolla (varsayılan F7) açılan küçük kontrol menüsü."""

    def __init__(self, ctl: "OcrController"):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.ctl = ctl
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.panel = QFrame()
        self.panel.setObjectName("ig")
        self.panel.setStyleSheet(MENU_QSS)
        outer.addWidget(self.panel)
        self.panel_lay = QVBoxLayout(self.panel)
        self.panel_lay.setContentsMargins(12, 10, 12, 10)
        self.content: QWidget | None = None
        self.lay = QVBoxLayout()
        self.setFixedWidth(300)
        self._win_done = False

    # -- yardımcılar
    def _btn(self, text: str, key: str, slot) -> QPushButton:
        row = QPushButton()
        row.setObjectName("ig")
        row.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(row)
        h.setContentsMargins(8, 0, 8, 0)
        t = QLabel(text)
        t.setAttribute(Qt.WA_TransparentForMouseEvents)
        k = QLabel(key)
        k.setObjectName("igKey")
        k.setAttribute(Qt.WA_TransparentForMouseEvents)
        h.addWidget(t, 1)
        h.addWidget(k)
        row.setMinimumHeight(30)
        row.clicked.connect(slot)
        self.lay.addWidget(row)
        return row

    def _line(self):
        f = QFrame()
        f.setObjectName("igLine")
        self.lay.addSpacing(4)
        self.lay.addWidget(f)
        self.lay.addSpacing(2)

    def _section(self, text: str):
        lb = QLabel(text.upper())
        lb.setObjectName("igSec")
        self.lay.addWidget(lb)

    def rebuild(self) -> None:
        # Eski içeriği (iç içe satırlar dahil) tamamen kaldır, yenisini kur
        if self.content is not None:
            self.panel_lay.removeWidget(self.content)
            self.content.hide()
            self.content.deleteLater()
        self.content = QWidget()
        self.content.setObjectName("igContent")
        self.content.setAttribute(Qt.WA_TranslucentBackground)
        self.lay = QVBoxLayout(self.content)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(2)
        self.panel_lay.addWidget(self.content)
        ctl = self.ctl
        keys = {v: hotkey_label(k) for k, v in ctl.hotkey_map().items()}
        head = QHBoxLayout()
        title = QLabel("GLOSSA")
        title.setObjectName("igTitle")
        head.addWidget(title)
        head.addStretch(1)
        x = QPushButton("×")
        x.setObjectName("igClose")
        x.clicked.connect(self.hide)
        head.addWidget(x)
        self.lay.addLayout(head)
        st = "duraklatıldı" if ctl.paused else ("çalışıyor" if ctl.running else "kapalı")
        info = QLabel(f"{st}  ·  {ctl.profile_name}  ·  {ctl.engine_name or 'OCR'}")
        info.setObjectName("igMuted")
        self.lay.addWidget(info)
        self._line()
        self._btn("Bölge çevirisini " + ("sürdür" if ctl.paused else "duraklat"), keys.get("duraklat", ""),
                  lambda: (ctl.command("duraklat"), self.rebuild()))
        self._btn("Ekranı bir kez çevir", keys.get("ekran", ""), lambda: (self.hide(), ctl.translate_screen()))
        self._btn("Yeni bölge seç", keys.get("bolge", ""), lambda: (self.hide(), ctl.add_region()))
        self._btn("Çevirileri " + ("göster" if ctl.hidden else "gizle"), "",
                  lambda: (ctl.set_hidden(not ctl.hidden), self.rebuild()))

        if ctl.regions:
            self._section("Bölgeler")
            for r in ctl.regions:
                row = QHBoxLayout()
                row.setContentsMargins(8, 2, 0, 2)
                cb = QCheckBox(r.name)
                cb.setChecked(r.active)
                cb.toggled.connect(lambda v, rid=r.id: ctl.update_region(rid, active=v))
                mode = QComboBox()
                for m in ("otomatik", "satir", "paragraf"):
                    mode.addItem(MODE_NAMES[m], m)
                mode.setCurrentIndex(max(0, mode.findData(r.mode)))
                mode.currentIndexChanged.connect(lambda i, rid=r.id, c=mode: ctl.update_region(rid, mode=c.itemData(i)))
                row.addWidget(cb, 1)
                row.addWidget(mode)
                self.lay.addLayout(row)

        self._section("Görünüm")
        row = QHBoxLayout()
        row.setContentsMargins(8, 2, 0, 2)
        for key, text in (("oyun", "Oyuna uyumlu"), ("kutu", "Koyu kutu")):
            b = QPushButton(text)
            b.setObjectName("igSmall")
            b.setFocusPolicy(Qt.NoFocus)
            b.setCheckable(True)
            b.setChecked(ctl.ocfg.get("gorunum", "oyun") == key)
            b.clicked.connect(lambda _=False, k=key: (ctl.set_option("gorunum", k), self.rebuild()))
            row.addWidget(b)
        row.addStretch(1)
        self.lay.addLayout(row)
        row = QHBoxLayout()
        row.setContentsMargins(8, 2, 0, 2)
        lb = QLabel("Yazı boyu")
        row.addWidget(lb, 1)
        scale = float(ctl.ocfg.get("olcek", 1.0))
        for txt, d in (("−", -0.05), ("+", 0.05)):
            b = QPushButton(txt)
            b.setObjectName("igSmall")
            b.clicked.connect(lambda _=False, d=d: (ctl.set_option("olcek", round(min(1.6, max(0.6, float(ctl.ocfg.get("olcek", 1.0)) + d)), 2)), self.rebuild()))
            row.addWidget(b)
            if txt == "−":
                v = QLabel(f"%{round(scale * 100)}")
                v.setObjectName("igKey")
                v.setFixedWidth(42)
                v.setAlignment(Qt.AlignCenter)
                row.addWidget(v)
        self.lay.addLayout(row)
        self._line()
        self._btn("Ekran çevirisini kapat", keys.get("durdur", ""), lambda: (self.hide(), ctl.stop()))
        foot = QLabel(f"{keys.get('panel', 'F7')} ya da Esc ile kapanır")
        foot.setObjectName("igMuted")
        self.lay.addWidget(foot)
        self.content.adjustSize()
        self.panel.adjustSize()
        self.adjustSize()
        self.resize(self.width(), self.sizeHint().height())

    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
            return
        self.rebuild()
        g = self.ctl.screen.availableGeometry()
        self.adjustSize()
        self.move(g.right() - self.width() - 24, g.top() + 24)
        self.show()
        self.raise_()
        self.activateWindow()

    def showEvent(self, e):
        super().showEvent(e)
        if sys.platform == "win32" and not self._win_done:
            self._win_done = True
            try:   # menü ekran okumasına karışmasın
                ctypes.windll.user32.SetWindowDisplayAffinity(int(self.winId()), WDA_EXCLUDEFROMCAPTURE)
            except Exception:  # noqa: BLE001
                pass

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(e)


class OcrController(QObject):
    """Bölgeleri izler, çeviriyi overlay'e çizer. Arayüzden ve komut satırından kullanılır."""

    log = Signal(str)
    status = Signal(str)
    running_changed = Signal(bool)
    regions_changed = Signal()
    options_changed = Signal()
    _result = Signal(object)
    _hide_req = Signal()
    _show_req = Signal()

    def __init__(self, cfg: dict, translator_factory, profile_name: str, profile_path: Path,
                 grab=None, screen: QScreen | None = None):
        super().__init__()
        self.cfg = cfg
        self.ocfg = cfg["ocr"]
        self.translator_factory = translator_factory
        self.profile_name = profile_name
        self.profile_path = Path(profile_path)
        self.regions: list[Region] = load_regions(self.profile_path)
        self._grab_override = grab
        self.screen = screen or self._pick_screen()
        self.overlay: Overlay | None = None
        self.selector: RegionSelector | None = None
        self.hotkeys = HotkeyBridge()
        self.hotkeys.triggered.connect(self.command)
        self.running = False
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._screen_req = threading.Event()
        self._hidden_evt = threading.Event()
        self._last: dict[str, Result] = {}
        self._screen_timer = QTimer(self, singleShot=True, timeout=lambda: self._clear("ekran"))
        self._result.connect(self._on_result)
        self._hide_req.connect(self._hide_for_capture)
        self._show_req.connect(self._show_after_capture)
        self.engine_name = ""
        self.translator = None
        self.paused = False
        self.hidden = False
        self._shown_screen = 0        # ekran hafızasından gösterilen kaydın numarası
        self._dismissed = 0           # kullanıcının F10 ile kapattığı kayıt
        self.menu: InGameMenu | None = None

    # ---------------------------------------------------------------- ayarlar
    def _pick_screen(self) -> QScreen:
        screens = QGuiApplication.screens()
        idx = int(self.ocfg.get("monitor", 1)) - 1
        return screens[idx] if 0 <= idx < len(screens) else QGuiApplication.primaryScreen()

    def style(self) -> dict:
        o = self.ocfg
        return {"gorunum": o.get("gorunum", "oyun"), "saydamlik": float(o.get("saydamlik", 1.0)),
                "yazi_tipi": o.get("yazi_tipi", "Segoe UI"), "kalin": bool(o.get("kalin", False)),
                "olcek": float(o.get("olcek", 1.0))}

    def apply_style(self) -> None:
        if self.overlay:
            self.overlay.style = dict(DEFAULT_STYLE, **self.style())
            self.overlay._fm.clear()
            for key, res in list(self._last.items()):
                self._render(res)

    def set_profile(self, name: str, path: Path) -> None:
        was = self.running
        if was:
            self.stop()
        self.profile_name, self.profile_path = name, Path(path)
        self.regions = load_regions(self.profile_path)
        self.regions_changed.emit()
        if was:
            self.start()

    def hotkey_map(self) -> dict[str, str]:
        o = self.ocfg
        return {o.get("kisayol_panel", "<f7>"): "panel",
                o.get("kisayol_bolge", "<f8>"): "bolge", o.get("kisayol_altyazi", "<f9>"): "duraklat",
                o.get("kisayol_menu", "<f10>"): "ekran", o.get("kisayol_cikis", "<ctrl>+<f12>"): "durdur"}

    # ---------------------------------------------------------------- bölgeler
    def add_region(self) -> None:
        if self.selector:
            return
        phys = self.overlay.phys if self.overlay else physical_rect(self.screen)
        self.selector = RegionSelector(self.screen, phys, self.regions)
        self.selector.done.connect(self._region_selected)
        self.selector.show()

    def _region_selected(self, rect) -> None:
        self.selector = None
        if not rect:
            return
        n = len(self.regions) + 1
        r = Region(rect, f"Bölge {n}")
        with self._lock:
            self.regions.append(r)
        save_regions(self.profile_path, self.regions)
        self.regions_changed.emit()
        if self.menu and self.menu.isVisible():
            self.menu.rebuild()
        self.log.emit(f"Yeni bölge eklendi: {r.name}")
        if self.overlay:
            self.overlay.flash(f"{r.name} eklendi", 1800)

    def update_region(self, rid: str, **kw) -> None:
        with self._lock:
            for r in self.regions:
                if r.id == rid:
                    for k, v in kw.items():
                        setattr(r, k, v)
                    if self.running and ("mode" in kw or "active" in kw):
                        self._clear(rid)
                        self._reset_tracker(rid)
        save_regions(self.profile_path, self.regions)

    def remove_region(self, rid: str) -> None:
        with self._lock:
            self.regions = [r for r in self.regions if r.id != rid]
        self._clear(rid)
        save_regions(self.profile_path, self.regions)
        self.regions_changed.emit()

    def _reset_tracker(self, rid: str) -> None:
        p = getattr(self, "_pipeline", None)
        if p and rid in p.trackers:
            p.trackers[rid].reset()

    # ---------------------------------------------------------------- çalıştır / durdur
    def start(self) -> None:
        if self.running:
            return
        self.translator = self.translator_factory(self.profile_name)
        if self.overlay is None:
            self.overlay = Overlay(self.screen, self.style())
        self.overlay.show()
        self.running = True
        err = self.hotkeys.start(self.hotkey_map())
        if err:
            self.log.emit(f"Kısayollar açılamadı: {err}")
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()
        self.running_changed.emit(True)
        keys = self.hotkey_map()
        names = {v: hotkey_label(k) for k, v in keys.items()}
        self.overlay.flash(f"Ekran çevirisi açık  ·  {names['panel']}: menü  ·  {names['bolge']}: bölge ekle  ·  "
                           f"{names['ekran']}: ekranı çevir", 4500)
        if not self.regions:
            self.log.emit(f"Henüz bölge yok. Oyunda {names['bolge']} tuşuna basıp çevrilecek alanı seç.")

    def stop(self) -> None:
        if not self.running:
            return
        self.running = False
        self.hotkeys.stop()
        if self.menu:
            self.menu.hide()
        if self._thread:
            self._thread.join(timeout=3)
        self._thread = None
        self._last.clear()
        if self.overlay:
            self.overlay.clear_all()
            self.overlay.hide()
        if self.translator:
            try:
                self.translator.close()
            except Exception:  # noqa: BLE001
                pass
            self.translator = None
        self.running_changed.emit(False)
        self.status.emit("Durdu")

    def set_hidden(self, hidden: bool) -> None:
        self.hidden = hidden
        if self.overlay:
            self.overlay.setVisible(self.running and not hidden)

    def set_option(self, key: str, value) -> None:
        self.ocfg[key] = value
        try:
            from ..config import set_config_value
            set_config_value("ocr", key, value)
        except OSError:
            pass
        self.apply_style()
        self.options_changed.emit()

    def command(self, cmd: str) -> None:
        if cmd == "panel":
            if self.menu is None:
                self.menu = InGameMenu(self)
            self.menu.toggle()
        elif cmd == "bolge":
            self.add_region()
        elif cmd == "ekran":
            self.translate_screen()
        elif cmd == "duraklat":
            self.paused = not self.paused
            if self.paused:
                for r in self.regions:
                    self._clear(r.id)
            if self.overlay:
                self.overlay.flash("Bölge çevirisi " + ("DURAKLATILDI" if self.paused else "DEVAM EDİYOR"), 1500)
        elif cmd == "durdur":
            self.stop()

    def translate_screen(self) -> None:
        if not self.running:
            self.start()
        if "ekran" in self._last:
            self._dismissed = self._shown_screen
            self._clear("ekran")
            return
        self._dismissed = 0
        if self.overlay:
            self.overlay.flash("Ekran okunuyor...", 1500)
        self._screen_req.set()

    # ---------------------------------------------------------------- işçi
    def _grab(self, sct, rect) -> np.ndarray:
        if self._grab_override:
            return self._grab_override(rect)
        x0, y0, x1, y1 = rect
        shot = sct.grab({"left": int(x0), "top": int(y0), "width": int(x1 - x0), "height": int(y1 - y0)})
        bgra = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
        return np.ascontiguousarray(bgra[:, :, 2::-1])

    def _clip(self, rect, bounds):
        x0, y0, x1, y1 = rect
        bx0, by0, bx1, by1 = bounds
        r = (max(x0, bx0), max(y0, by0), min(x1, bx1), min(y1, by1))
        return r if r[2] - r[0] > 4 and r[3] - r[1] > 4 else None

    def _worker(self) -> None:
        from ..modes.ocr.engines import FallbackEngine, RapidOcrEngine, make_engine
        try:
            primary = make_engine(self.ocfg.get("motor", "otomatik"), self.cfg["ceviri"].get("kaynak_dil", "en"),
                                  self.log.emit)
            engine = FallbackEngine(primary, RapidOcrEngine, self.log.emit)
        except Exception as e:  # noqa: BLE001
            self.log.emit(f"OCR motoru başlatılamadı: {e}")
            return
        self.engine_name = engine.name
        sct = None
        if not self._grab_override:
            import mss
            sct = mss.mss()
        from ..modes.ocr.memory import KnownStrings, ScreenMemory
        known = KnownStrings.from_table(self.profile_path / "ceviri_tablosu.csv")
        if len(known):
            self.log.emit(f"Oyun dosyalarından {len(known)} hazır çeviri yüklendi.")
        memory = ScreenMemory(self.profile_path / "ekran_hafizasi.pkl") if self.ocfg.get("ekran_hafiza", True) else None
        pipeline = self._pipeline = Pipeline(engine, self.translator, int(self.ocfg.get("baglam_satir", 4)),
                                             known if len(known) else None, memory)
        bounds = self.overlay.bounds()
        interval = max(0.05, float(self.ocfg.get("yenileme_ms", 200)) / 1000)
        auto_every = max(0.15, float(self.ocfg.get("ekran_kontrol_ms", 300)) / 1000)
        can_auto = self.overlay.capture_safe or self._grab_override is not None
        self.log.emit("Çeviri penceresi ekran görüntüsünden gizlenebiliyor: " + ("evet" if can_auto else
                      "HAYIR (Windows 10 2004 öncesi?). Menü çevirileri birkaç saniye sonra kendiliğinden kapanacak."))
        last_auto = 0.0
        self.status.emit(f"Çalışıyor · {engine.name}" + (f" · {len(memory)} ekran hafızada" if memory else ""))
        while self.running:
            t0 = time.time()
            try:
                if self._screen_req.is_set():
                    self._screen_req.clear()
                    self._capture_screen(sct, pipeline, bounds)
                elif memory is not None and can_auto and t0 - last_auto >= auto_every and not self.paused:
                    last_auto = t0
                    res = pipeline.check_screen(self._grab(sct, bounds), (bounds[0], bounds[1]), bounds,
                                                self._shown_screen)
                    if res and self.running:
                        if res.kind == "temizle":
                            self._dismissed = 0
                            self.log.emit("Ekran değişti, menü çevirisi kaldırıldı.")
                        if not (res.kind == "ekran" and res.snap_id == self._dismissed):
                            self._result.emit(res)
                if not self.paused:
                    with self._lock:
                        regions = [r for r in self.regions if r.active]
                    for r in regions:
                        rect = self._clip(r.rect, bounds)
                        if not rect:
                            continue
                        self._handle_region(pipeline, r, self._grab(sct, rect), bounds)
            except Exception as e:  # noqa: BLE001
                self.log.emit(f"Hata: {type(e).__name__}: {e}")
                time.sleep(1)
            time.sleep(max(0.0, interval - (time.time() - t0)))

    def _handle_region(self, pipeline: Pipeline, r, img, bounds) -> None:
        """Okuma hiç beklemez; çeviri arka planda yapılır. Çeviri gelene kadar yazı değiştiyse
        (bölgenin sayacı ilerlediyse) eski çeviri ekrana basılmaz."""
        from ..modes.ocr.pipeline import Result, looks_complete
        ev = pipeline.read_region(r, img)
        if ev is None:
            return
        kind, blocks, texts = ev
        gens = self.__dict__.setdefault("_gens", {})
        tr = pipeline.tracker(r)
        if kind == "temizle":
            gens[r.id] = gens.get(r.id, 0) + 1
            self._result.emit(Result("temizle", r.id, [], [], bounds))
            return
        if kind == "aday":
            if looks_complete(texts):            # büyük ihtimalle tamam: çeviriyi şimdiden başlat
                pipeline.translate_async(texts, tr.context(pipeline.context_lines))
            return
        g = gens[r.id] = gens.get(r.id, 0) + 1
        fut = pipeline.translate_async(texts, tr.context(pipeline.context_lines))

        def done(f, rid=r.id, g=g, blocks=blocks, texts=texts):
            try:
                translations = f.result()
            except Exception as e:  # noqa: BLE001
                self.log.emit(f"Çeviri hatası: {e}")
                return
            tr.remember(texts)
            if self.running and gens.get(rid) == g:
                self._result.emit(Result("bolge", rid, blocks, translations, bounds))
        fut.add_done_callback(done)

    def _capture_screen(self, sct, pipeline: Pipeline, bounds) -> None:
        safe = self.overlay.capture_safe or self._grab_override is not None
        if not safe:   # kendi çizdiklerimiz okunmasın
            self._hidden_evt.clear()
            self._hide_req.emit()
            self._hidden_evt.wait(1.0)
            time.sleep(0.08)
        try:
            img = self._grab(sct, bounds)
        finally:
            if not safe:
                self._show_req.emit()
        res = pipeline.process_screen(img, (bounds[0], bounds[1]), bounds)
        if not res.blocks:
            self.log.emit("Ekranda okunabilir yazı bulunamadı.")
        self._result.emit(res)

    def _hide_for_capture(self):
        if self.overlay:
            self.overlay.setVisible(False)
            QGuiApplication.processEvents()
        self._hidden_evt.set()

    def _show_after_capture(self):
        if self.overlay and self.running and not self.hidden:
            self.overlay.setVisible(True)

    # ---------------------------------------------------------------- çizim (ana iş parçacığı)
    def _on_result(self, res: Result) -> None:
        if not self.running or not self.overlay:
            return
        if res.kind == "temizle":
            self._clear(res.key)
            return
        self._last[res.key] = res
        self._render(res)
        if res.kind == "ekran":
            self._shown_screen = res.snap_id
            if res.from_memory and self.overlay:
                self.overlay.flash("Kayıtlı çeviri", 900)
            sec = float(self.ocfg.get("menu_sure_sn", 20))
            auto_ok = bool(res.snap_id) and (self.overlay.capture_safe or self._grab_override is not None)
            if not auto_ok:   # ekran değişimini izleyemiyorsak süreyle kapat
                self._screen_timer.start(int((sec if sec > 0 else 8) * 1000))

    def _render(self, res: Result) -> None:
        ov = self.overlay
        scale = float(self.ocfg.get("olcek", 1.0))
        placed = place_blocks(res.blocks, res.translations, ov.measure, res.bounds, scale)
        if res.kind == "bolge" and not (ov.capture_safe or self._grab_override is not None):
            # Bu Windows sürümünde kendi penceremizi görüntüden gizleyemiyoruz: üstüne değil,
            # bölgenin hemen üstüne çiz ki okuma bozulmasın.
            region = next((r for r in self.regions if r.id == res.key), None)
            if region:
                dy = region.rect[3] - region.rect[1] + 6
                for p in placed:
                    p.rect = (p.rect[0], p.rect[1] - dy, p.rect[2], p.rect[3] - dy)
                    p.lines = [(x, y - dy, t) for x, y, t in p.lines]
        ov.set_layer(res.key, placed)

    def _clear(self, key: str) -> None:
        if key == "ekran":
            self._shown_screen = 0
        self._last.pop(key, None)
        if self.overlay:
            self.overlay.clear_layer(key)


__all__ = ["Overlay", "RegionSelector", "OcrController", "MODE_NAMES", "hotkey_label"]
