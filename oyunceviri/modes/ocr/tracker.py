"""Bölge takibi: ekrandaki değişimi algılar, yazı sabitlenince bir kez okur, satırlar
gerçekten değişmediyse tekrar çevirmez. Arayüzden bağımsızdır (test edilebilir)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .layout import Line, lines_changed


def thumb(rgb: np.ndarray, step: int = 4) -> np.ndarray:
    """Değişim tespiti için küçük gri kopya."""
    small = rgb[::step, ::step]
    return (small[..., 0].astype(np.uint16) * 77 + small[..., 1].astype(np.uint16) * 150
            + small[..., 2].astype(np.uint16) * 29 >> 8).astype(np.uint8)


@dataclass
class Event:
    kind: str                                    # "yeni" | "temizle"
    lines: list[Line] = field(default_factory=list)


class RegionTracker:
    def __init__(self, change_threshold: float = 3.0, stable_frames: int = 1, refresh_frames: int = 25):
        self.change_threshold = change_threshold
        self.stable_frames = stable_frames
        self.refresh_frames = refresh_frames      # değişim olmasa da arada bir yeniden oku
        self.prev: np.ndarray | None = None
        self.pending = True
        self.stable = 0
        self.idle = 0
        self.last_texts: list[str] = []
        self.shown = False
        self.history: deque[str] = deque(maxlen=12)

    def reset(self) -> None:
        self.prev = None
        self.pending = True
        self.stable = 0
        self.idle = 0
        self.last_texts = []

    def should_read(self, rgb: np.ndarray) -> bool:
        """Bu kare OCR'a gönderilmeli mi? (yazı değişti ve artık sabit)"""
        t = thumb(rgb)
        if self.prev is None or self.prev.shape != t.shape:
            self.prev = t
            self.pending, self.stable = True, 0
            return False
        diff = float(np.mean(np.abs(t.astype(np.int16) - self.prev.astype(np.int16))))
        self.prev = t
        if diff > self.change_threshold:
            self.pending, self.stable = True, 0
            return False
        if self.pending:
            self.stable += 1
            if self.stable >= self.stable_frames:
                self.pending = False
                self.idle = 0
                return True
            return False
        self.idle += 1
        if self.refresh_frames and self.idle >= self.refresh_frames:
            self.idle = 0
            return True
        return False

    def on_lines(self, lines: list[Line]) -> Event | None:
        texts = [l.text.strip() for l in sorted(lines, key=lambda l: (l.y0, l.x0)) if l.text.strip()]
        if not texts:
            if self.shown:
                self.shown = False
                self.last_texts = []
                return Event("temizle")
            return None
        if not lines_changed(self.last_texts, texts):
            return None
        self.last_texts = texts
        self.shown = True
        return Event("yeni", lines)

    def context(self, n: int) -> list[str]:
        return list(self.history)[-n:] if n > 0 else []

    def remember(self, texts: list[str]) -> None:
        for t in texts:
            if t not in self.history:
                self.history.append(t)
