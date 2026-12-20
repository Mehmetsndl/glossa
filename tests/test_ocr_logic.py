"""OCR tarafının arayüzden bağımsız kısımları: satır birleştirme, altyazı takibi, gerçek OCR."""

import glob

import numpy as np
import pytest

from oyunceviri.modes.ocr.engines import Box, group_blocks, group_lines
from oyunceviri.modes.ocr.layout import Line, build_blocks
from oyunceviri.modes.ocr.tracker import RegionTracker


def test_group_lines_merges_overlaps_and_splits_columns():
    boxes = [
        Box("You shouldn't have come", 102, 45, 512, 75),
        Box("back here, Arthur.", 516, 44, 806, 78),
        Box("[E]", 201, 116, 250, 148),
        Box("Press", 101, 117, 193, 144),
        Box("to open", 253, 117, 387, 149),
        Box("n the inventory", 371, 113, 604, 149),
        Box("80%", 1500, 118, 1560, 146),     # aynı satırda ama uzak sütun
    ]
    lines = group_lines(boxes)
    texts = [ln.text for ln in lines]
    assert texts == ["You shouldn't have come back here, Arthur.",
                     "Press [E] to open the inventory", "80%"]


def test_group_blocks_paragraphs():
    lines = [
        Box("The ancient sword was forged", 100, 100, 600, 130),
        Box("in the fires of the north.", 100, 135, 520, 165),
        Box("Options", 100, 400, 220, 440),
        Box("Quit", 100, 470, 180, 510),
    ]
    blocks = group_blocks(lines)
    assert [b.text for b in blocks] == [
        "The ancient sword was forged in the fires of the north.", "Options", "Quit"]


def _frame(val):
    return np.full((60, 400, 3), val, dtype=np.uint8)


def test_tracker_reads_once_when_stable():
    t = RegionTracker(refresh_frames=0)
    a, b = _frame(10), _frame(200)
    assert not t.should_read(a)          # ilk kare
    assert t.should_read(a)              # sabit -> oku
    assert not t.should_read(a)          # değişmedi -> tekrar okuma
    assert not t.should_read(b)          # değişiyor
    assert t.should_read(b)              # sabitlendi -> oku
    assert t.on_lines([Line("Hello there, traveler.", 0, 0, 100, 20)]).kind == "aday"
    assert t.should_read(b)              # doğrulama için hemen yeniden okur
    ev = t.on_lines([Line("Hello there, traveler.", 0, 0, 100, 20)])
    assert ev.kind == "yeni"
    assert t.on_lines([Line("Hello there, traveIer.", 0, 0, 100, 20)]) is None   # OCR titremesi
    assert t.on_lines([]) is None        # tek boş okuma silmez
    assert t.on_lines([]).kind == "temizle"
    assert t.on_lines([]) is None


fonts = [f for f in glob.glob("/usr/share/fonts/**/*.ttf", recursive=True) if "LiberationSans-Regular" in f]


@pytest.mark.skipif(not fonts, reason="font yok")
def test_real_rapidocr_wide_subtitle_strip():
    """Geniş ve basık altyazı şeridi: dolgu olmadan RapidOCR hiçbir şey bulamıyordu."""
    pytest.importorskip("rapidocr_onnxruntime")
    from PIL import Image, ImageDraw, ImageFont
    from oyunceviri.modes.ocr.engines import RapidOcrEngine
    from oyunceviri.modes.ocr.pipeline import read_lines

    img = Image.new("RGB", (1320, 125), (28, 33, 38))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(fonts[0], 36)
    for i, t in enumerate(["We need to reach the castle", "before the sun goes down."]):
        w = d.textlength(t, font=f)
        d.text(((1320 - w) / 2, 12 + i * 50), t, font=f, fill=(255, 255, 255))
    rgb = np.asarray(img)
    lines = read_lines(RapidOcrEngine(), rgb, (300, 880))
    assert len(lines) == 2 and lines[0].y0 > 880
    blocks = build_blocks(lines, "otomatik", (300, 880, 1620, 1005))
    assert len(blocks) == 1 and blocks[0].align == "center"
    assert blocks[0].text.lower() == "we need to reach the castle before the sun goes down."
    assert all(c > 200 for c in blocks[0].fg)
