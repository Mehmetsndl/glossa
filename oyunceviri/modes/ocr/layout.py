"""Ekrandaki yazının yerleşimini koruyan çeviri düzeni.

Amaç: çeviri, orijinal yazının durduğu yerde, aynı hizada, aynı satır aralığında,
mümkün olduğunca aynı boyutta ve renkte görünsün.

  - Olay kaydı (log) gibi her satırı ayrı bir olay olan yerler satır satır kalır.
  - Satır sonunda kaydırılmış (devam eden) cümleler tek blok olarak çevrilir, sonra
    orijinaldeki satır sayısına ve genişliğe göre yeniden sarılır.
  - Ortalanmış altyazılar ortalı, sağa yaslı HUD yazıları sağa yaslı kalır.

Bu dosya arayüzden bağımsızdır; yazı genişliğini ölçen fonksiyon dışarıdan verilir.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

RGB = tuple[int, int, int]
Measure = Callable[[str, float], float]   # (metin, piksel boyu) -> genişlik

MODES = ("otomatik", "satir", "paragraf")
MODE_NAMES = {"otomatik": "Otomatik", "satir": "Satır satır", "paragraf": "Tek paragraf"}


@dataclass
class Line:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    fg: RGB = (255, 255, 255)
    bg: RGB = (16, 18, 22)

    @property
    def h(self) -> float:
        return max(1.0, self.y1 - self.y0)

    @property
    def w(self) -> float:
        return max(1.0, self.x1 - self.x0)

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Block:
    lines: list[Line] = field(default_factory=list)
    align: str = "left"          # left | center | right

    @property
    def text(self) -> str:
        out = ""
        for ln in self.lines:
            t = ln.text.strip()
            if not out:
                out = t
            elif out.endswith("-") and t[:1].islower():
                out = out[:-1] + t
            else:
                out += " " + t
        return out

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        return (min(l.x0 for l in self.lines), min(l.y0 for l in self.lines),
                max(l.x1 for l in self.lines), max(l.y1 for l in self.lines))

    @property
    def line_h(self) -> float:
        return statistics.median(l.h for l in self.lines)

    @property
    def pitch(self) -> float:
        """Satır başları arasındaki mesafe."""
        if len(self.lines) < 2:
            return self.line_h * 1.3
        ys = sorted(l.y0 for l in self.lines)
        return statistics.median(b - a for a, b in zip(ys, ys[1:]))

    @property
    def fg(self) -> RGB:
        return _median_rgb([l.fg for l in self.lines])

    @property
    def bg(self) -> RGB:
        return _median_rgb([l.bg for l in self.lines])


def _median_rgb(colors: list[RGB]) -> RGB:
    arr = np.array(colors, dtype=np.int32)
    return tuple(int(v) for v in np.median(arr, axis=0))  # type: ignore[return-value]


# ------------------------------------------------------------------ renk

def sample_colors(img: np.ndarray, box: tuple[float, float, float, float]) -> tuple[RGB, RGB]:
    """Kutudaki yazının rengini (fg) ve arkasındaki zemini (bg) tahmin eder."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return (255, 255, 255), (16, 18, 22)
    pad = max(2, int((y1 - y0) * 0.25))
    ox0, oy0, ox1, oy1 = max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)
    outer = img[oy0:oy1, ox0:ox1].reshape(-1, 3).astype(np.int32)
    mask = np.ones((oy1 - oy0, ox1 - ox0), dtype=bool)
    mask[y0 - oy0:y1 - oy0, x0 - ox0:x1 - ox0] = False
    ring = outer[mask.reshape(-1)]
    inner = img[y0:y1, x0:x1].reshape(-1, 3).astype(np.int32)
    if len(ring) < 8:   # kutu ekran kenarında: iç bölgenin kenar piksellerini kullan
        edge = np.concatenate([img[y0, x0:x1], img[y1 - 1, x0:x1], img[y0:y1, x0], img[y0:y1, x1 - 1]])
        ring = edge.reshape(-1, 3).astype(np.int32)
    bg = np.median(ring, axis=0)
    d = np.sqrt(((inner - bg) ** 2).sum(axis=1))
    thr = np.percentile(d, 88)
    sel = inner[d >= max(thr, 1)]
    fg = np.median(sel, axis=0) if len(sel) else np.array([255, 255, 255])
    if np.sqrt(((fg - bg) ** 2).sum()) < 70:   # zayıf kontrast: okunur renk seç
        lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
        fg = np.array([20, 20, 20]) if lum > 150 else np.array([250, 250, 250])
    return tuple(int(v) for v in fg), tuple(int(v) for v in bg)  # type: ignore[return-value]


# ------------------------------------------------------------------ bloklara ayırma

TERMINAL = ".!?…:;\"”»)]’'"
_BULLET = re.compile(r"^(?:[-–—•·*>›»]\s?|\[\d|\(\d|\d{1,2}[:.]\d{2}\b|\d+[.)]\s|[+-]\d)")
_FUNCTION_WORDS = {
    "the", "a", "an", "and", "or", "but", "to", "of", "with", "for", "from", "in", "on", "at", "by",
    "your", "my", "his", "her", "their", "our", "its", "is", "are", "was", "were", "be", "that",
    "this", "these", "those", "as", "into", "onto", "than", "then", "if", "you", "we", "will", "can",
    "not", "no", "have", "has", "had", "it", "i", "so", "who", "which", "when", "where",
}


def continues(prev: Line, nxt: Line, first: Line) -> bool:
    """nxt satırı prev satırındaki cümlenin devamı mı?"""
    h = prev.h
    if not (0.72 < nxt.h / h < 1.38):
        return False
    gap = nxt.y0 - prev.y1
    if not (-0.3 * h < gap < 0.8 * h):
        return False
    left = abs(nxt.x0 - first.x0) < 0.8 * h
    center = abs(nxt.cx - prev.cx) < 0.8 * h
    right = abs(nxt.x1 - prev.x1) < 0.8 * h
    if not (left or center or right):
        return False
    a, b = prev.text.rstrip(), nxt.text.lstrip()
    if not a or not b or _BULLET.match(b):
        return False
    if a[-1] in "-–,":
        return True
    if b[0].islower():
        return True
    if a[-1] in TERMINAL:
        return False
    last_word = re.split(r"\W+", a.lower().rstrip(" .,"))[-1] if a else ""
    return last_word in _FUNCTION_WORDS


def detect_align(block: Block, region: tuple[float, float, float, float] | None) -> str:
    lines = block.lines
    if len(lines) > 1:
        dev = {
            "left": statistics.pstdev(l.x0 for l in lines),
            "center": statistics.pstdev(l.cx for l in lines),
            "right": statistics.pstdev(l.x1 for l in lines),
        }
        best = min(dev, key=lambda k: (round(dev[k] / max(1.0, block.line_h * 0.25)), ["left", "center", "right"].index(k)))
        return best
    if region:
        rx0, _, rx1, _ = region
        rw = max(1.0, rx1 - rx0)
        ln = lines[0]
        near_left = (ln.x0 - rx0) < 0.04 * rw
        near_right = (rx1 - ln.x1) < 0.04 * rw
        centered = abs(ln.cx - (rx0 + rx1) / 2) < 0.05 * rw
        if centered and not near_left and not near_right:
            return "center"
        if near_right and not near_left:
            return "right"
    return "left"


def build_blocks(lines: list[Line], mode: str = "otomatik",
                 region: tuple[float, float, float, float] | None = None) -> list[Block]:
    """Satırları çeviri birimlerine (blok) ayırır."""
    lines = [l for l in lines if l.text.strip()]
    if not lines:
        return []
    lines.sort(key=lambda l: (l.y0, l.x0))
    blocks: list[Block] = []
    if mode == "satir":
        blocks = [Block([l]) for l in lines]
    elif mode == "paragraf":
        blocks = [Block(lines)]
    else:
        for ln in lines:
            target = None
            for blk in reversed(blocks):
                last = blk.lines[-1]
                if ln.y0 - last.y1 > 1.5 * last.h:
                    continue
                if continues(last, ln, blk.lines[0]):
                    target = blk
                    break
            if target:
                target.lines.append(ln)
            else:
                blocks.append(Block([ln]))
    for b in blocks:
        b.align = detect_align(b, region)
    return blocks


# ------------------------------------------------------------------ yerleştirme

@dataclass
class Placed:
    """Ekrana çizilecek bir blok (fiziksel piksel koordinatları)."""
    rect: tuple[float, float, float, float]
    lines: list[tuple[float, float, str]]     # (x, satır üstü y, metin)
    px: float                                 # yazı boyu (piksel)
    fg: RGB
    bg: RGB
    align: str
    source: str = ""
    translation: str = ""
    line_h: float = 0.0                       # orijinal satır yüksekliği (dikey ortalama için)


def wrap(text: str, width: float, measure: Callable[[str], float]) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = cur + " " + w
        if measure(cand) <= width:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def estimate_px(line: Line, measure: Measure, font_ratio: float = 0.97) -> float:
    """Orijinal yazının piksel boyunu tahmin eder: satırın genişliği (aynı metni bizim fontla
    ölçerek) ve yüksekliği birlikte kullanılır. Böylece çeviri orijinalle aynı ölçekte görünür."""
    by_h = line.h * font_ratio
    w = measure(line.text, 20.0)
    if w <= 0 or len(line.text) < 3:
        return by_h
    by_w = 20.0 * line.w / w
    by_w = min(max(by_w, by_h * 0.7), by_h * 1.45)
    return 0.6 * by_w + 0.4 * by_h


def place_blocks(blocks: list[Block], translations: list[str], measure: Measure,
                 bounds: tuple[float, float, float, float], scale: float = 1.0) -> list[Placed]:
    """Bir bölgedeki tüm blokları birlikte yerleştirir: aynı fonttaki satırlar (ör. log)
    aynı boyda, aynı sol hizada çizilir; OCR'ın satırdan satıra oynamasını yok sayar."""
    if not blocks:
        return []
    est = {id(l): estimate_px(l, measure) for b in blocks for l in b.lines}
    values = sorted(est.values())

    def group_px(v: float) -> float:
        return statistics.median([x for x in values if abs(x - v) <= 0.22 * v])

    lefts = sorted(b.bbox[0] for b in blocks if b.align == "left")

    def snap_left(x: float, lh: float) -> float:
        near = [v for v in lefts if abs(v - x) <= 0.45 * lh]
        return statistics.median(near) if near else x

    out = []
    for b, t in zip(blocks, translations):
        px = statistics.median(group_px(est[id(l)]) for l in b.lines)
        x0 = snap_left(b.bbox[0], b.line_h) if b.align == "left" else None
        out.append(place_block(b, t, measure, bounds, scale, base_px=px, x0_override=x0))
    return stack(out, bounds)


def _shift(p: Placed, dy: float) -> Placed:
    x0, y0, x1, y1 = p.rect
    return Placed((x0, y0 + dy, x1, y1 + dy), [(x, y + dy, t) for x, y, t in p.lines], p.px, p.fg, p.bg,
                  p.align, p.source, p.translation, p.line_h)


def _overlaps_x(a: Placed, b: Placed) -> bool:
    return a.rect[0] < b.rect[2] and b.rect[0] < a.rect[2]


def stack(placed: list[Placed], bounds: tuple[float, float, float, float], gap: float = 2.0) -> list[Placed]:
    """Türkçesi uzayıp alttaki bloğa taşan blokları çakışmayacak şekilde alt alta dizer.
    Sıra korunur; alt sınıra taşan grup bütün olarak yukarı kaydırılır (yerinden fırlamaz)."""
    if len(placed) < 2:
        return placed
    order = sorted(range(len(placed)), key=lambda i: placed[i].rect[1])
    out = list(placed)
    done: list[int] = []
    for i in order:
        p = out[i]
        need = max((out[j].rect[3] + gap for j in done if _overlaps_x(out[j], p)), default=p.rect[1])
        if need > p.rect[1]:
            p = out[i] = _shift(p, need - p.rect[1])
        done.append(i)
    over = max(p.rect[3] for p in out) - bounds[3]
    if over > 0:   # en alttaki taştı: hepsini birlikte yukarı al
        lift = min(over, min(p.rect[1] for p in out) - bounds[1])
        if lift > 0:
            out = [_shift(p, -lift) for p in out]
    return out


def place_block(block: Block, translation: str, measure: Measure,
                bounds: tuple[float, float, float, float], scale: float = 1.0,
                font_ratio: float = 0.97, base_px: float | None = None,
                x0_override: float | None = None) -> Placed:
    """Çeviriyi bloğun orijinal yerleşimine göre sarar ve konumlar.

    base_px: orijinal yazının tahmini boyu (verilmezse satır yüksekliğinden hesaplanır).
    """
    bx0, by0, bx1, by1 = block.bbox
    n = len(block.lines)
    lh = block.line_h
    base = max(9.0, (base_px if base_px else lh * font_ratio) * scale)
    min_px = max(8.0, base * 0.68)
    left_bound, top_bound, right_bound, bottom_bound = bounds
    bw = bx1 - bx0
    # Yazının taşabileceği yatay alan
    if block.align == "left":
        room = right_bound - bx0
    elif block.align == "right":
        room = bx1 - left_bound
    else:
        room = 2 * min(block.bbox[0] + bw / 2 - left_bound, right_bound - (bx0 + bw / 2))
    room = max(room, bw)
    if n == 1:
        limit = min(room, max(bw * 1.35, bw + 3 * lh))
    else:
        limit = min(room, bw * 1.08)

    px = base
    chosen: list[str] | None = None
    while px >= min_px:
        lines = wrap(translation, limit, lambda t: measure(t, px))
        if len(lines) <= n and all(measure(t, px) <= limit * 1.02 for t in lines):
            chosen = lines
            break
        px -= max(0.5, base * 0.04)
    if chosen is None:
        # Sığmadı: en küçük boyda, gerekirse fazladan satırla
        px = min_px
        chosen = wrap(translation, limit, lambda t: measure(t, px))

    pitch = block.pitch if n > 1 else lh * 1.25
    pitch = max(pitch, px * 1.12)
    widths = [measure(t, px) for t in chosen]
    total_h = (len(chosen) - 1) * pitch + px * 1.15
    # Orijinal blokla aynı dikey ortada ya da üstte başla
    y_start = by0 if len(chosen) >= n else by0 + ((by1 - by0) - total_h) / 2
    if y_start + total_h > bottom_bound:
        y_start = max(top_bound, bottom_bound - total_h)
    placed_lines = []
    for i, (t, w) in enumerate(zip(chosen, widths)):
        if block.align == "center":
            x = (bx0 + bx1) / 2 - w / 2
        elif block.align == "right":
            x = bx1 - w
        else:
            x = bx0 if x0_override is None else x0_override
        x = min(max(x, left_bound), max(left_bound, right_bound - w))
        placed_lines.append((x, y_start + i * pitch, t))
    pad_x = max(3.0, lh * 0.22)
    pad_y = max(2.0, lh * 0.14)
    tx0 = min(x for x, _, _ in placed_lines)
    tx1 = max(x + w for (x, _, _), w in zip(placed_lines, widths))
    ty1 = y_start + total_h
    rect = (min(bx0, tx0) - pad_x, min(by0, y_start) - pad_y, max(bx1, tx1) + pad_x, max(by1, ty1) + pad_y)
    rect = (max(left_bound, rect[0]), max(top_bound, rect[1]), min(right_bound, rect[2]), min(bottom_bound, rect[3]))
    return Placed(rect, placed_lines, px, block.fg, block.bg, block.align, block.text, translation,
                  max(lh, px * 1.1))


def lines_changed(old: list[str], new: list[str], ratio: float = 0.86) -> bool:
    """Ekrandaki satırlar gerçekten değişti mi? (OCR titremesini değişim saymaz)"""
    import difflib
    if len(old) != len(new):
        return True
    for a, b in zip(old, new):
        if difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio() < ratio:
            return True
    return False
