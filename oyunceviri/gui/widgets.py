"""Mağaza tarzı arayüz parçaları: kapak kartı, raf, afiş (hero), akışlı ızgara, simgeler,
Steam görsellerinin arka planda yüklenmesi."""

from __future__ import annotations

import hashlib
import math
import threading

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QObject, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QIcon, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap)
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLayout, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

from . import theme

# ------------------------------------------------------------------ simgeler


def nav_icon(kind: str, color: str = "#ffffff", size: int = 20) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), 1.7)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    s = size
    if kind == "magaza":              # etiket
        path = QPainterPath()
        path.moveTo(s * .18, s * .2)
        path.lineTo(s * .55, s * .2)
        path.lineTo(s * .85, s * .5)
        path.lineTo(s * .52, s * .83)
        path.lineTo(s * .18, s * .5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawEllipse(QPointF(s * .36, s * .37), s * .05, s * .05)
    elif kind == "kutuphane":         # 2x2 ızgara
        for x in (.18, .54):
            for y in (.18, .54):
                p.drawRoundedRect(QRectF(s * x, s * y, s * .28, s * .28), 2.5, 2.5)
    elif kind == "ekran":             # monitör
        p.drawRoundedRect(QRectF(s * .14, s * .2, s * .72, s * .48), 3, 3)
        p.drawLine(QPointF(s * .5, s * .68), QPointF(s * .5, s * .8))
        p.drawLine(QPointF(s * .34, s * .82), QPointF(s * .66, s * .82))
    elif kind == "ayarlar":           # dişli
        p.drawEllipse(QPointF(s * .5, s * .5), s * .13, s * .13)
        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(QPointF(s * .5 + math.cos(a) * s * .22, s * .5 + math.sin(a) * s * .22),
                       QPointF(s * .5 + math.cos(a) * s * .32, s * .5 + math.sin(a) * s * .32))
        p.drawEllipse(QPointF(s * .5, s * .5), s * .22, s * .22)
    elif kind == "kayit":             # satırlar
        for i, w in enumerate((.6, .45, .6, .35)):
            y = s * (.27 + i * .16)
            p.drawLine(QPointF(s * .2, y), QPointF(s * (.2 + w), y))
    elif kind == "instagram":         # yuvarlak kare + mercek
        p.drawRoundedRect(QRectF(s * .18, s * .18, s * .64, s * .64), s * .18, s * .18)
        p.drawEllipse(QPointF(s * .5, s * .5), s * .14, s * .14)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(s * .67, s * .33), s * .025, s * .025)
    elif kind == "github":            # köşeli parantez: kod
        p.drawPolyline([QPointF(s * .36, s * .28), QPointF(s * .16, s * .5), QPointF(s * .36, s * .72)])
        p.drawPolyline([QPointF(s * .64, s * .28), QPointF(s * .84, s * .5), QPointF(s * .64, s * .72)])
        p.drawLine(QPointF(s * .56, s * .24), QPointF(s * .44, s * .76))
    elif kind == "mail":              # zarf
        p.drawRoundedRect(QRectF(s * .16, s * .26, s * .68, s * .48), 2.5, 2.5)
        p.drawPolyline([QPointF(s * .18, s * .3), QPointF(s * .5, s * .54), QPointF(s * .82, s * .3)])
    elif kind == "indir":             # aşağı ok + tepsi
        p.drawLine(QPointF(s * .5, s * .18), QPointF(s * .5, s * .62))
        p.drawPolyline([QPointF(s * .32, s * .45), QPointF(s * .5, s * .63), QPointF(s * .68, s * .45)])
        p.drawPolyline([QPointF(s * .2, s * .66), QPointF(s * .2, s * .8), QPointF(s * .8, s * .8),
                        QPointF(s * .8, s * .66)])
    p.end()
    return QIcon(pm)


# ------------------------------------------------------------------ yer tutucu görseller


def _palette(name: str) -> tuple[QColor, QColor]:
    h = int(hashlib.md5(name.encode("utf-8")).hexdigest()[:6], 16)
    hue = h % 360
    c1 = QColor.fromHsl(hue, 150, 70)
    c2 = QColor.fromHsl((hue + 40) % 360, 170, 28)
    return c1, c2


def placeholder_art(name: str, w: int, h: int, title: bool = True) -> QPixmap:
    """Kapak bulunamayan oyunlar için ada göre renklenen, yazılı bir kapak."""
    pm = QPixmap(w, h)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c1, c2 = _palette(name)
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0, c1)
    g.setColorAt(1, c2)
    p.fillRect(0, 0, w, h, g)
    # hafif desen
    p.setPen(Qt.NoPen)
    rnd = int(hashlib.md5(name.encode()).hexdigest()[6:14], 16)
    for i in range(5):
        r = (rnd >> (i * 5)) & 31
        p.setBrush(QColor(255, 255, 255, 10 + r % 10))
        rad = (0.35 + (r % 7) / 10) * max(w, h)
        p.drawEllipse(QPointF(w * ((r * 37 % 100) / 100), h * ((r * 61 % 100) / 100)), rad / 2, rad / 2)
    if title:
        f = QFont("Segoe UI")
        f.setBold(True)
        f.setPixelSize(max(14, int(min(w, h * 0.75) / 7)))
        p.setFont(f)
        p.setPen(QColor(255, 255, 255, 235))
        rect = QRectF(w * 0.08, h * 0.45, w * 0.84, h * 0.5)
        p.drawText(rect, Qt.AlignLeft | Qt.AlignBottom | Qt.TextWordWrap, name)
    p.end()
    return pm


# ------------------------------------------------------------------ Steam görselleri


class ArtStore(QObject):
    """Steam kapak/afiş görsellerini arka planda indirir, hazır olunca haber verir."""

    updated = Signal(str)          # "<appid>_<tür>"
    resolved = Signal()            # Steam dışı bir oyunun kapağı adından bulundu

    _inst: "ArtStore | None" = None

    @classmethod
    def get(cls) -> "ArtStore":
        if cls._inst is None:
            cls._inst = ArtStore()
        return cls._inst

    def __init__(self):
        super().__init__()
        self._cache: dict[str, QPixmap | None] = {}
        self._pending: set[str] = set()
        from ..community import steam
        steam.listeners.append(lambda *_: self.resolved.emit())

    def pixmap(self, appid: str, kind: str) -> QPixmap | None:
        if not appid:
            return None
        k = f"{appid}_{kind}"
        if k in self._cache:
            return self._cache[k]
        from ..community.steam import cover_path
        f = cover_path(appid, kind)
        if f.exists():
            img = QImage(str(f))
            pm = QPixmap.fromImage(img) if not img.isNull() else None
            self._cache[k] = pm
            return pm
        if k not in self._pending:
            self._pending.add(k)
            threading.Thread(target=self._fetch, args=(appid, kind, k), daemon=True).start()
        return None

    def _fetch(self, appid: str, kind: str, k: str):
        from ..community.steam import fetch
        try:
            ok = fetch(appid, kind)
        except Exception:  # noqa: BLE001
            ok = None
        self._pending.discard(k)
        if ok:
            self.updated.emit(k)


def draw_cover(p: QPainter, rect: QRectF, pm: QPixmap) -> None:
    """Görseli kutuyu dolduracak şekilde (kırparak) çizer."""
    sw, sh = pm.width(), pm.height()
    scale = max(rect.width() / sw, rect.height() / sh)
    w, h = rect.width() / scale, rect.height() / scale
    src = QRectF((sw - w) / 2, (sh - h) / 2, w, h)
    p.drawPixmap(rect, pm, src)


# ------------------------------------------------------------------ kapak kartı


class CoverCard(QWidget):
    clicked = Signal()

    W, H = 172, 230

    def __init__(self, title: str, subtitle: str = "", appid: str = "", badge: str = "",
                 badge_color: str = theme.ACCENT, menu=None):
        super().__init__()
        self.title, self.subtitle, self.appid = title, subtitle, appid
        self.badge, self.badge_color = badge, badge_color
        self.menu = menu
        self.hover = False
        self.setFixedSize(self.W, self.H + 54)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self._ph = placeholder_art(title, self.W * 2, self.H * 2)
        ArtStore.get().updated.connect(self._art_ready)

    def _art_ready(self, k: str):
        if self.appid and k.startswith(self.appid + "_"):
            self.update()

    def enterEvent(self, e):
        self.hover = True
        self.update()

    def leaveEvent(self, e):
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        elif e.button() == Qt.RightButton and self.menu:
            self.menu(self.mapToGlobal(e.position().toPoint()))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(0, 0, self.W, self.H)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.save()
        p.setClipPath(path)
        pm = ArtStore.get().pixmap(self.appid, "kapak") if self.appid else None
        draw_cover(p, r, pm or self._ph)
        if self.hover:
            p.fillRect(r, QColor(255, 255, 255, 26))
        p.restore()
        if self.badge:
            f = QFont("Segoe UI")
            f.setPixelSize(11)
            f.setBold(True)
            p.setFont(f)
            fm = QFontMetricsF(f)
            bw = fm.horizontalAdvance(self.badge) + 14
            br = QRectF(8, 8, bw, 20)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(self.badge_color))
            p.drawRoundedRect(br, 6, 6)
            p.setPen(QColor("white"))
            p.drawText(br, Qt.AlignCenter, self.badge)
        f = QFont("Segoe UI")
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT))
        fm = QFontMetricsF(f)
        p.drawText(QPointF(2, self.H + 20), fm.elidedText(self.title, Qt.ElideRight, self.W - 4))
        if self.subtitle:
            f2 = QFont("Segoe UI")
            f2.setPixelSize(12)
            p.setFont(f2)
            p.setPen(QColor(theme.MUTED))
            p.drawText(QPointF(2, self.H + 39),
                       QFontMetricsF(f2).elidedText(self.subtitle, Qt.ElideRight, self.W - 4))
        p.end()


class AddCard(QWidget):
    clicked = Signal()

    def __init__(self, text: str = "Oyun ekle"):
        super().__init__()
        self.text = text
        self.hover = False
        self.setFixedSize(CoverCard.W, CoverCard.H + 54)
        self.setCursor(Qt.PointingHandCursor)

    def enterEvent(self, e):
        self.hover = True
        self.update()

    def leaveEvent(self, e):
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, CoverCard.W - 2, CoverCard.H - 2)
        p.setPen(QPen(QColor("#3a3a42" if not self.hover else theme.ACCENT), 1.5, Qt.DashLine))
        p.setBrush(QColor(theme.CARD if not self.hover else theme.CARD_2))
        p.drawRoundedRect(r, 12, 12)
        p.setPen(QPen(QColor(theme.MUTED if not self.hover else theme.TEXT), 2.2))
        c = r.center()
        p.drawLine(QPointF(c.x() - 14, c.y() - 10), QPointF(c.x() + 14, c.y() - 10))
        p.drawLine(QPointF(c.x(), c.y() - 24), QPointF(c.x(), c.y() + 4))
        f = QFont("Segoe UI")
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(r.x(), c.y() + 14, r.width(), 24), Qt.AlignCenter, self.text)
        p.end()


# ------------------------------------------------------------------ raf (yatay kaydırmalı)


class Rail(QWidget):
    def __init__(self, title: str, cards: list[QWidget], sub: str = ""):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        head = QHBoxLayout()
        t = QLabel(title)
        t.setObjectName("railTitle")
        head.addWidget(t)
        if sub:
            s = QLabel(sub)
            s.setObjectName("muted")
            head.addWidget(s)
        head.addStretch(1)
        lay.addLayout(head)
        inner = QWidget()
        h = QHBoxLayout(inner)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        for c in cards:
            h.addWidget(c)
        h.addStretch(1)
        sa = QScrollArea()
        sa.setWidget(inner)
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sa.setFixedHeight(CoverCard.H + 54 + 14)
        lay.addWidget(sa)


# ------------------------------------------------------------------ afiş (hero)


class Hero(QWidget):
    """Büyük görselli afiş. Görselin üstünde soldan karartma ve içerik katmanı."""

    def __init__(self, height: int = 360, radius: int = 18):
        super().__init__()
        self.setFixedHeight(height)
        self.radius = radius
        self.name = ""
        self.appid = ""
        self._ph: QPixmap | None = None
        self.content = QVBoxLayout(self)
        self.content.setContentsMargins(44, 36, 44, 36)
        self.content.setSpacing(10)
        self.dots: tuple[int, int] = (0, 0)
        ArtStore.get().updated.connect(self._art_ready)

    def set_art(self, name: str, appid: str = "") -> None:
        self.name, self.appid = name, appid
        self._ph = placeholder_art(name, 1600, 600, title=False)
        self.update()

    def _art_ready(self, k: str):
        if self.appid and k.startswith(self.appid + "_"):
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius)
        p.setClipPath(path)
        pm = None
        if self.appid:
            pm = ArtStore.get().pixmap(self.appid, "afis") or ArtStore.get().pixmap(self.appid, "baslik")
        draw_cover(p, r, pm or self._ph or placeholder_art("?", 800, 300, False))
        g = QLinearGradient(0, 0, r.width(), 0)
        g.setColorAt(0, QColor(10, 10, 14, 235))
        g.setColorAt(0.45, QColor(10, 10, 14, 150))
        g.setColorAt(1, QColor(10, 10, 14, 0))
        p.fillRect(r, g)
        g2 = QLinearGradient(0, r.height() * 0.5, 0, r.height())
        g2.setColorAt(0, QColor(10, 10, 14, 0))
        g2.setColorAt(1, QColor(10, 10, 14, 170))
        p.fillRect(r, g2)
        n, cur = self.dots
        if n > 1:
            x = r.width() - 44 - n * 22
            for i in range(n):
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 230 if i == cur else 90))
                p.drawRoundedRect(QRectF(x + i * 22, r.height() - 30, 16 if i == cur else 8, 6), 3, 3)
        p.end()


# ------------------------------------------------------------------ akışlı ızgara


class FlowLayout(QLayout):
    def __init__(self, parent=None, spacing: int = 18):
        super().__init__(parent)
        self._items = []
        self._sp = spacing

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, rect, test):
        x, y, line = rect.x(), rect.y(), 0
        for it in self._items:
            sz = it.sizeHint()
            if x + sz.width() > rect.right() and line > 0:
                x = rect.x()
                y += line + self._sp
                line = 0
            if not test:
                it.setGeometry(QRect(x, y, sz.width(), sz.height()))
            x += sz.width() + self._sp
            line = max(line, sz.height())
        return y + line - rect.y()


# ------------------------------------------------------------------ bildirim


class Toast(QLabel):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        self.hide()
        self._t = QTimer(self, singleShot=True, timeout=self.hide)

    def show_text(self, text: str, ms: int = 3200):
        self.setText(text)
        self.adjustSize()
        p = self.parentWidget()
        self.move(p.width() - self.width() - 28, p.height() - self.height() - 28)
        self.raise_()
        self.show()
        self._t.start(ms)


def stat_block(value: str, label: str) -> QWidget:
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(0)
    a = QLabel(value)
    a.setObjectName("stat")
    b = QLabel(label)
    b.setObjectName("small")
    v.addWidget(a)
    v.addWidget(b)
    w.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return w
