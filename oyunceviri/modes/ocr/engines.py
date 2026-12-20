"""OCR motorları ve okunan kutuları satır/paragraf halinde birleştirme.

- windows  : Windows'un kendi OCR'ı (çok hızlı). İngilizce OCR paketi yoksa
             Windows'un kullanıcı diliyle (ör. Türkçe) çalışır, Latin harfleri yine okur.
- rapidocr : Bilgisayarda çalışan yapay zeka OCR'ı (daha yavaş, süslü fontlarda daha iyi).
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Box:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    score: float = 1.0

    @property
    def h(self) -> float:
        return max(1.0, self.y1 - self.y0)

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class Block:
    """Ekranda birlikte duran bir veya birden fazla satır (çevrilecek birim)."""
    lines: list[Box] = field(default_factory=list)

    @property
    def text(self) -> str:
        out = ""
        for ln in self.lines:
            t = ln.text.strip()
            if not out:
                out = t
            elif out.endswith("-") and t[:1].islower():
                out = out[:-1] + t          # satır sonu tirelemesi
            else:
                out += " " + t
        return out

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        return (min(b.x0 for b in self.lines), min(b.y0 for b in self.lines),
                max(b.x1 for b in self.lines), max(b.y1 for b in self.lines))

    @property
    def line_h(self) -> float:
        return statistics.median(b.h for b in self.lines)


# ------------------------------------------------------------------ motorlar

class OcrEngine:
    name = ""

    def recognize(self, rgb: np.ndarray) -> list[Box]:
        raise NotImplementedError


class RapidOcrEngine(OcrEngine):
    name = "rapidocr"

    def __init__(self, min_score: float = 0.5):
        self.min_score = min_score
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore
            self.kind = "eski"
        except ImportError:
            from rapidocr import RapidOCR  # type: ignore
            self.kind = "yeni"
        self.engine = RapidOCR()

    @staticmethod
    def _pad(rgb: np.ndarray) -> tuple[np.ndarray, int, int]:
        """Çok geniş/basık kırpmalarda (altyazı şeridi gibi) RapidOCR yazıyı bulamıyor;
        görüntüyü kenar rengiyle doldurup daha kareye yakın hale getiririz."""
        h, w = rgb.shape[:2]
        th = min(max(h, int(w * 0.5)), max(h, 1400))
        tw = min(max(w, int(h * 0.5)), max(w, 1400))
        if th == h and tw == w:
            return rgb, 0, 0
        border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
        color = np.median(border, axis=0).astype(np.uint8)
        top, left = (th - h) // 2, (tw - w) // 2
        out = np.empty((th, tw, 3), dtype=np.uint8)
        out[:] = color
        out[top:top + h, left:left + w] = rgb
        return out, top, left

    def recognize(self, rgb):
        h0, w0 = rgb.shape[:2]
        padded, top, left = self._pad(rgb)
        bgr = np.ascontiguousarray(padded[:, :, ::-1])
        items = []
        if self.kind == "eski":
            res, _ = self.engine(bgr)
            for pts, txt, score in res or []:
                items.append((pts, txt, float(score)))
        else:
            out = self.engine(bgr)
            if getattr(out, "boxes", None) is not None:
                items = list(zip(out.boxes, out.txts, [float(s) for s in out.scores]))
        boxes = []
        for pts, txt, score in items:
            if score < self.min_score or not str(txt).strip():
                continue
            xs = [p[0] - left for p in pts]
            ys = [p[1] - top for p in pts]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            if not (0 <= cx <= w0 and 0 <= cy <= h0):
                continue          # dolgu alanında bulunan sahte sonuç
            boxes.append(Box(str(txt), max(0, min(xs)), max(0, min(ys)), min(w0, max(xs)), min(h0, max(ys)), score))
        return boxes


class WindowsOcrEngine(OcrEngine):
    name = "windows"

    def __init__(self, lang: str = "en"):
        import asyncio

        from winrt.windows.globalization import Language  # type: ignore
        from winrt.windows.media.ocr import OcrEngine as WinOcr  # type: ignore

        engine = None
        for tag in (f"{lang}-US", lang):
            try:
                language = Language(tag)
                if WinOcr.is_language_supported(language):
                    engine = WinOcr.try_create_from_language(language)
                    if engine:
                        break
            except Exception:  # noqa: BLE001
                continue
        if engine is None:
            engine = WinOcr.try_create_from_user_profile_languages()
        if engine is None:
            raise RuntimeError("Windows OCR kullanılamıyor (dil paketi yok).")
        self.engine = engine
        self.lang_tag = engine.recognizer_language.language_tag
        try:
            self.max_dim = int(WinOcr.max_image_dimension)
        except Exception:  # noqa: BLE001
            self.max_dim = 2600
        self.loop = asyncio.new_event_loop()

    def _bitmap(self, rgb: np.ndarray):
        from winrt.windows.graphics.imaging import (  # type: ignore
            BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap)
        from winrt.windows.storage.streams import DataWriter  # type: ignore

        h, w = rgb.shape[:2]
        bgra = np.empty((h, w, 4), dtype=np.uint8)
        bgra[..., 0] = rgb[..., 2]
        bgra[..., 1] = rgb[..., 1]
        bgra[..., 2] = rgb[..., 0]
        bgra[..., 3] = 255
        data = bgra.tobytes()
        writer = DataWriter()
        try:
            writer.write_bytes(data)
        except TypeError:
            writer.write_bytes(list(data))
        buf = writer.detach_buffer()
        return SoftwareBitmap.create_copy_from_buffer(
            buf, BitmapPixelFormat.BGRA8, w, h, BitmapAlphaMode.PREMULTIPLIED)

    def recognize(self, rgb):
        h, w = rgb.shape[:2]
        scale = 1.0
        if max(h, w) > self.max_dim:
            scale = self.max_dim / max(h, w)
            rgb = _resize(rgb, scale)
        result = self.loop.run_until_complete(self.engine.recognize_async(self._bitmap(rgb)))
        boxes = []
        for line in result.lines:
            words = list(line.words)
            if not words:
                continue
            xs0 = [wd.bounding_rect.x for wd in words]
            ys0 = [wd.bounding_rect.y for wd in words]
            xs1 = [wd.bounding_rect.x + wd.bounding_rect.width for wd in words]
            ys1 = [wd.bounding_rect.y + wd.bounding_rect.height for wd in words]
            boxes.append(Box(line.text, min(xs0) / scale, min(ys0) / scale,
                             max(xs1) / scale, max(ys1) / scale, 1.0))
        return boxes


def _resize(rgb: np.ndarray, scale: float) -> np.ndarray:
    from PIL import Image
    h, w = rgb.shape[:2]
    img = Image.fromarray(rgb).resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.BILINEAR)
    return np.asarray(img)


def make_engine(kind: str = "otomatik", lang: str = "en", log=print) -> OcrEngine:
    kind = (kind or "otomatik").lower()
    if kind in ("otomatik", "windows"):
        try:
            e = WindowsOcrEngine(lang)
            log(f"OCR: Windows OCR ({e.lang_tag})")
            return e
        except Exception as ex:  # noqa: BLE001
            if kind == "windows":
                log(f"Windows OCR açılamadı ({ex}), RapidOCR kullanılacak.")
    try:
        e = RapidOcrEngine()
    except ImportError as ex:
        raise RuntimeError(
            "Kullanılabilir OCR motoru yok. Windows OCR açılamadı ve RapidOCR kurulu değil.\n"
            "Windows Ayarlar > Saat ve dil > Dil bölümünden İngilizce dilini ekle ya da\n"
            "Python 3.12 ile kur.bat'ı yeniden çalıştır.") from ex
    log("OCR: RapidOCR")
    return e


class FallbackEngine(OcrEngine):
    """Birinci motor hata verirse kalıcı olarak ikinciye geçer."""

    def __init__(self, primary: OcrEngine, factory, log=print):
        self.primary = primary
        self.factory = factory
        self.log = log
        self.name = primary.name

    def recognize(self, rgb):
        try:
            return self.primary.recognize(rgb)
        except Exception as ex:  # noqa: BLE001
            if isinstance(self.primary, RapidOcrEngine):
                raise
            try:
                fallback = self.factory()
            except ImportError:
                raise ex from None      # RapidOCR kurulu değil: asıl hatayı göster
            self.log(f"{self.primary.name} OCR hata verdi ({ex}); RapidOCR'a geçiliyor.")
            self.primary = fallback
            self.name = self.primary.name
            return self.primary.recognize(rgb)


# ------------------------------------------------------------------ birleştirme

def _merge_text(a: str, b: str) -> str:
    """Üst üste binen iki parçayı birleştirir ("to open" + "n the" -> "to open the")."""
    a, b = a.rstrip(), b.lstrip()
    for k in range(min(len(a), len(b), 6), 0, -1):
        if a[-k:].lower() == b[:k].lower() and (k > 1 or not a[-1].isspace()):
            return a + b[k:]
    return a + " " + b


def group_lines(boxes: list[Box]) -> list[Box]:
    """Aynı satırdaki kutuları soldan sağa birleştirir; uzak sütunları ayrı tutar."""
    if not boxes:
        return []
    boxes = sorted(boxes, key=lambda b: b.cy)
    bands: list[list[Box]] = []
    for b in boxes:
        for band in bands:
            y0 = min(x.y0 for x in band)
            y1 = max(x.y1 for x in band)
            overlap = min(y1, b.y1) - max(y0, b.y0)
            if overlap >= 0.5 * min(b.h, y1 - y0):
                band.append(b)
                break
        else:
            bands.append([b])
    lines: list[Box] = []
    for band in bands:
        band.sort(key=lambda b: b.x0)
        med_h = statistics.median(b.h for b in band)
        cur = Box(band[0].text, band[0].x0, band[0].y0, band[0].x1, band[0].y1, band[0].score)
        for b in band[1:]:
            gap = b.x0 - cur.x1
            if gap > 2.2 * med_h:
                lines.append(cur)
                cur = Box(b.text, b.x0, b.y0, b.x1, b.y1, b.score)
                continue
            text = _merge_text(cur.text, b.text) if gap < 0 else cur.text.rstrip() + " " + b.text.lstrip()
            cur = Box(text, cur.x0, min(cur.y0, b.y0), max(cur.x1, b.x1), max(cur.y1, b.y1),
                      min(cur.score, b.score))
        lines.append(cur)
    lines.sort(key=lambda b: (round(b.cy / max(1.0, b.h)), b.x0))
    return lines


def group_blocks(lines: list[Box]) -> list[Block]:
    """Alt alta, aynı hizada ve benzer boyuttaki satırları paragraf yapar."""
    blocks: list[Block] = []
    for ln in sorted(lines, key=lambda b: (b.y0, b.x0)):
        best = None
        for blk in blocks:
            last = blk.lines[-1]
            x0, _, x1, _ = blk.bbox
            gap = ln.y0 - last.y1
            similar = 0.7 < ln.h / last.h < 1.4
            h_overlap = min(x1, ln.x1) - max(x0, ln.x0)
            aligned = (h_overlap > 0.3 * min(x1 - x0, ln.x1 - ln.x0)
                       or abs(ln.x0 - x0) < 1.5 * last.h)
            # Bir satırın alttakine "devam etmesi" için uzun olması gerekir (kısa menü
            # öğeleri alt alta dursa da ayrı kalır).
            wrapped = (last.x1 - last.x0) >= 6 * last.h
            if -0.3 * last.h < gap < 0.6 * last.h and similar and aligned and wrapped:
                best = blk
                break
        if best:
            best.lines.append(ln)
        else:
            blocks.append(Block([ln]))
    return blocks


_JUNK = re.compile(r"^[\W_]{0,3}$")


def clean_text(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    return "" if _JUNK.match(s) else s
