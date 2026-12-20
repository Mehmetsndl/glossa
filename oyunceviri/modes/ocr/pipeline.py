"""Ekran çevirisinin arayüzden bağımsız akışı: bölgeler, okuma, bloklama, çeviri."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from ...translate import Translator
from .engines import OcrEngine, clean_text, group_lines
from .layout import Block, Line, build_blocks, sample_colors
from .memory import KnownStrings, ScreenMemory
from .tracker import RegionTracker


@dataclass
class Region:
    rect: tuple[int, int, int, int]          # fiziksel piksel, ekranın sol üstüne göre mutlak
    name: str = "Bölge"
    mode: str = "otomatik"                    # otomatik | satir | paragraf
    active: bool = True
    id: str = ""

    def __post_init__(self):
        if not self.id:
            self.id = uuid.uuid4().hex[:8]
        self.rect = tuple(int(v) for v in self.rect)  # type: ignore[assignment]


def load_regions(profile: Path) -> list[Region]:
    f = Path(profile) / "bolgeler.json"
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return [Region(**{k: v for k, v in d.items() if k in ("rect", "name", "mode", "active", "id")})
                for d in data]
    except (OSError, ValueError, TypeError):
        pass
    old = Path(profile) / "bolge.json"    # eski sürümden tek bölge
    try:
        r = json.loads(old.read_text(encoding="utf-8")).get("bolge")
        if r and len(r) == 4:
            return [Region(tuple(r), "Altyazı")]
    except (OSError, ValueError, AttributeError):
        pass
    return []


def save_regions(profile: Path, regions: list[Region]) -> None:
    f = Path(profile) / "bolgeler.json"
    f.write_text(json.dumps([asdict(r) for r in regions], ensure_ascii=False, indent=2), encoding="utf-8")


def read_lines(engine: OcrEngine, img: np.ndarray, offset: tuple[float, float] = (0, 0)) -> list[Line]:
    """Görüntüdeki yazıyı satırlar halinde okur, her satırın rengini/zeminini örnekler."""
    ox, oy = offset
    out = []
    for b in group_lines(engine.recognize(img)):
        t = clean_text(b.text)
        if not t:
            continue
        fg, bg = sample_colors(img, (b.x0, b.y0, b.x1, b.y1))
        out.append(Line(t, b.x0 + ox, b.y0 + oy, b.x1 + ox, b.y1 + oy, fg, bg))
    return out


@dataclass
class Result:
    kind: str                                  # "bolge" | "temizle" | "ekran"
    key: str                                   # bölge id'si ya da "ekran"
    blocks: list[Block]
    translations: list[str]
    bounds: tuple[float, float, float, float]  # yazının taşabileceği alan
    snap_id: int = 0                           # ekran hafızasındaki kaydın numarası
    from_memory: bool = False


class Pipeline:
    def __init__(self, engine: OcrEngine, translator: Translator, context_lines: int = 4,
                 known: KnownStrings | None = None, memory: ScreenMemory | None = None):
        self.engine = engine
        self.translator = translator
        self.context_lines = context_lines
        self.known = known
        self.memory = memory
        self.trackers: dict[str, RegionTracker] = {}
        self.known_hits = 0

    def tracker(self, region: Region) -> RegionTracker:
        t = self.trackers.get(region.id)
        if t is None:
            t = self.trackers[region.id] = RegionTracker()
        return t

    def translate(self, texts: list[str], context: list[str] | None = None) -> list[str]:
        """Önce oyun dosyalarından gelen hazır çeviriler, kalanlar için çeviri motoru."""
        out: list[str | None] = [None] * len(texts)
        if self.known:
            for i, t in enumerate(texts):
                hit = self.known.lookup(t)
                if hit is not None:
                    out[i] = hit
                    self.known_hits += 1
        rest = [i for i, v in enumerate(out) if v is None]
        if rest:
            got = self.translator.translate_many([texts[i] for i in rest], context=context)
            for i, v in zip(rest, got):
                out[i] = v
        return [v if v is not None else t for v, t in zip(out, texts)]

    def process_region(self, region: Region, img: np.ndarray,
                       screen: tuple[float, float, float, float]) -> Result | None:
        tr = self.tracker(region)
        if not tr.should_read(img):
            return None
        x0, y0, _, _ = region.rect
        ev = tr.on_lines(read_lines(self.engine, img, (x0, y0)))
        if ev is None:
            return None
        if ev.kind == "temizle":
            return Result("temizle", region.id, [], [], screen)
        blocks = build_blocks(ev.lines, region.mode, region.rect)
        texts = [b.text for b in blocks]
        translations = self.translate(texts, context=tr.context(self.context_lines))
        tr.remember(texts)
        return Result("bolge", region.id, blocks, translations, screen)

    def process_screen(self, img: np.ndarray, offset: tuple[float, float],
                       screen: tuple[float, float, float, float]) -> Result:
        """Tüm ekranı çevirir. Bu ekran daha önce çevrildiyse hafızadan anında döner."""
        if self.memory is not None:
            snap = self.memory.match(img, offset)
            if snap:
                return Result("ekran", "ekran", snap.blocks, snap.translations, screen, snap.id, True)
        lines = read_lines(self.engine, img, offset)
        blocks = build_blocks(lines, "otomatik", screen)
        translations = self.translate([b.text for b in blocks])
        snap_id = 0
        if self.memory is not None and blocks:
            snap = self.memory.add(img, offset, blocks, translations)
            snap_id = snap.id if snap else 0
        return Result("ekran", "ekran", blocks, translations, screen, snap_id)

    def check_screen(self, img: np.ndarray, offset, screen, shown_id: int) -> Result | None:
        """Otomatik ekran hafızası: tanınan bir ekran geldiyse onu, ekran değiştiyse
        'temizle' döndürür; değişiklik yoksa None."""
        if self.memory is None or not len(self.memory):
            return None
        if shown_id:
            cur = next((s for s in self.memory.items if s.id == shown_id), None)
            if cur and self.memory.still_matches(cur, img, offset):
                return None
        snap = self.memory.match(img, offset)
        if snap:
            if snap.id == shown_id:
                return None
            return Result("ekran", "ekran", snap.blocks, snap.translations, screen, snap.id, True)
        if shown_id:
            return Result("temizle", "ekran", [], [], screen)
        return None
