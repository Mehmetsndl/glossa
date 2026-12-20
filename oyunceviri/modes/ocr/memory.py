"""Ekran hafızası ve bilinen metinler.

ScreenMemory: Bir kez çevrilen ekranları (ana menü, ayarlar...) hatırlar. Ekran tekrar
geldiğinde OCR ve çeviri yapmadan kayıtlı çeviriyi anında gösterir. Eşleştirme tüm ekrana
değil, yazıların durduğu küçük alanlara bakar; böylece arkada hareket eden menü
arka planları eşleşmeyi bozmaz.

KnownStrings: Oyun dosyalarından (sadece okunarak) çıkarılıp önceden çevrilmiş metinler.
OCR'ın okuduğu metin bunlardan birine çok benziyorsa (OCR harf hatası yapsa bile) hazır
çeviri kullanılır: hızlı, bedava ve oyunun kendi metniyle birebir.
"""

from __future__ import annotations

import csv
import difflib
import pickle
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .layout import Block

PROBE_W, PROBE_H = 48, 10


def _probe(img: np.ndarray, bbox, offset) -> np.ndarray | None:
    ox, oy = offset
    h, w = img.shape[:2]
    x0, y0, x1, y1 = (int(round(v)) for v in (bbox[0] - ox, bbox[1] - oy, bbox[2] - ox, bbox[3] - oy))
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 - x0 < 6 or y1 - y0 < 4:
        return None
    ys = np.linspace(y0, y1 - 1, PROBE_H).astype(int)
    xs = np.linspace(x0, x1 - 1, PROBE_W).astype(int)
    crop = img[ys][:, xs].astype(np.float32)
    g = crop[..., 0] * 0.299 + crop[..., 1] * 0.587 + crop[..., 2] * 0.114
    return g.astype(np.uint8)


def _scene(img: np.ndarray) -> np.ndarray:
    """Tüm ekranın çok küçük gri kopyası (büyük sahne değişimini yakalamak için)."""
    h, w = img.shape[:2]
    ys = np.linspace(0, h - 1, 36).astype(int)
    xs = np.linspace(0, w - 1, 64).astype(int)
    c = img[ys][:, xs].astype(np.float32)
    return (c[..., 0] * 0.299 + c[..., 1] * 0.587 + c[..., 2] * 0.114).astype(np.uint8)


@dataclass
class Snap:
    blocks: list[Block]
    translations: list[str]
    probes: list[tuple[tuple[float, float, float, float], np.ndarray]]
    size: tuple[int, int]
    used: float = field(default_factory=time.time)
    id: int = 0
    scene: np.ndarray | None = None


class ScreenMemory:
    def __init__(self, path: Path | None = None, max_items: int = 80, threshold: float = 14.0):
        self.path = Path(path) if path else None
        self.max_items = max_items
        self.threshold = threshold
        self.items: list[Snap] = []
        self._next = 1
        if self.path and self.path.exists():
            try:
                with open(self.path, "rb") as f:
                    self.items = pickle.load(f)
                self._next = max((s.id for s in self.items), default=0) + 1
            except Exception:  # noqa: BLE001 - bozuk hafıza dosyası: baştan başla
                self.items = []

    def save(self) -> None:
        if not self.path:
            return
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "wb") as f:
            pickle.dump(self.items, f)
        tmp.replace(self.path)

    def add(self, img: np.ndarray, offset, blocks: list[Block], translations: list[str]) -> Snap | None:
        biggest = sorted(blocks, key=lambda b: -(b.bbox[2] - b.bbox[0]) * (b.bbox[3] - b.bbox[1]))[:10]
        probes = [(b.bbox, p) for b in biggest if (p := _probe(img, b.bbox, offset)) is not None]
        if not probes:
            return None
        snap = Snap(blocks, translations, probes, img.shape[:2], id=self._next, scene=_scene(img))
        self._next += 1
        # aynı ekranın eski kaydını değiştir
        old = self.match(img, offset, touch=False)
        if old:
            self.items.remove(old)
        self.items.append(snap)
        if len(self.items) > self.max_items:
            self.items.sort(key=lambda s: s.used)
            self.items = self.items[-self.max_items:]
        self.save()
        return snap

    def score(self, snap: Snap, img: np.ndarray, offset) -> float | None:
        """Eşleşiyorsa ortalama fark, eşleşmiyorsa None."""
        if snap.size != img.shape[:2]:
            return None
        diffs = []
        ok = 0
        for bbox, p in snap.probes:
            q = _probe(img, bbox, offset)
            if q is None:
                continue
            d = float(np.mean(np.abs(q.astype(np.int16) - p.astype(np.int16))))
            diffs.append(d)
            ok += d <= self.threshold
        n = len(snap.probes)
        if not diffs or ok < max(1, int(np.ceil(n * 0.75))) or float(np.median(diffs)) > self.threshold * 0.75:
            return None
        if snap.scene is not None:   # ekranın tamamı bambaşka olduysa (oyuna girildi, yükleme ekranı...)
            g = float(np.mean(np.abs(_scene(img).astype(np.int16) - snap.scene.astype(np.int16))))
            if g > 45:
                return None
        return float(np.mean(diffs))

    def match(self, img: np.ndarray, offset, touch: bool = True) -> Snap | None:
        best, best_d = None, None
        for s in self.items:
            d = self.score(s, img, offset)
            if d is not None and (best_d is None or d < best_d):
                best, best_d = s, d
        if best and touch:
            best.used = time.time()
        return best

    def still_matches(self, snap: Snap, img: np.ndarray, offset) -> bool:
        return self.score(snap, img, offset) is not None

    def clear(self) -> None:
        self.items = []
        self.save()

    def __len__(self) -> int:
        return len(self.items)


_NORM = re.compile(r"[^0-9a-zçğıöşü]+")


def norm(s: str) -> str:
    return _NORM.sub("", s.lower())


class KnownStrings:
    def __init__(self, pairs: dict[str, str] | None = None):
        self.exact: dict[str, str] = {}
        self.by_len: dict[int, list[tuple[str, str]]] = {}
        for src, tr in (pairs or {}).items():
            k = norm(src)
            if len(k) < 2:
                continue
            self.exact.setdefault(k, tr)
            self.by_len.setdefault(len(k), []).append((k, tr))

    @classmethod
    def from_table(cls, table: Path) -> "KnownStrings":
        pairs: dict[str, str] = {}
        if table.exists():
            with open(table, encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    if r.get("ceviri") and r.get("orijinal"):
                        pairs.setdefault(r["orijinal"], r["ceviri"])
        return cls(pairs)

    def lookup(self, text: str, ratio: float = 0.85) -> str | None:
        k = norm(text)
        if len(k) < 2:
            return None
        hit = self.exact.get(k)
        if hit is not None or len(k) < 6:
            return hit
        span = max(1, int(len(k) * 0.12))
        best, best_r = None, ratio
        for n in range(len(k) - span, len(k) + span + 1):
            for cand, tr in self.by_len.get(n, ()):
                m = difflib.SequenceMatcher(None, k, cand, autojunk=False)
                if m.real_quick_ratio() < best_r or m.quick_ratio() < best_r:
                    continue
                r = m.ratio()
                if r >= best_r:
                    best, best_r = tr, r
        return best

    def __len__(self) -> int:
        return len(self.exact)
