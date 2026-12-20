"""Yerleşim motoru: log satırları ayrı kalmalı, kaydırılmış cümleler birleşmeli, hizalama korunmalı."""

import numpy as np

from oyunceviri.modes.ocr.layout import Block, Line, build_blocks, place_block, sample_colors, wrap
from oyunceviri.modes.ocr.tracker import RegionTracker


def L(text, x0, y0, w, h=24):
    return Line(text, x0, y0, x0 + w, y0 + h)


def measure(t, px):          # basit ölçü: her karakter 0.5 em
    return len(t) * px * 0.5


def test_log_lines_stay_separate():
    log = [
        L("You picked up Iron Sword", 20, 800, 300),
        L("Wolf attacked you for 12 damage", 20, 830, 390),
        L("Quest updated: The Lost Ring", 20, 860, 340),
        L("Arthur joined your party", 20, 890, 290),
        L("- Gold +50", 20, 920, 130),
    ]
    blocks = build_blocks(log, "otomatik", (0, 780, 600, 960))
    assert [b.text for b in blocks] == [l.text for l in log]
    assert all(b.align == "left" for b in blocks)


def test_wrapped_sentence_merges_and_centered():
    sub = [L("We need to reach the castle", 700, 900, 520, 36),
           L("before the sun goes down.", 730, 942, 460, 36)]
    blocks = build_blocks(sub, "otomatik", (300, 880, 1620, 1000))
    assert len(blocks) == 1
    assert blocks[0].text == "We need to reach the castle before the sun goes down."
    assert blocks[0].align == "center"


def test_function_word_continuation_and_two_sentences():
    a = build_blocks([L("Bring the sword to", 100, 100, 300), L("Arthur at the gate.", 100, 130, 300)])
    assert len(a) == 1
    b = build_blocks([L("Stay close to me.", 100, 100, 250), L("Wolves hunt at night.", 100, 130, 280)])
    assert len(b) == 2


def test_modes_force_layout():
    lines = [L("We need to reach the castle", 100, 100, 400), L("before the sun goes down.", 100, 130, 380)]
    assert len(build_blocks(lines, "satir")) == 2
    assert len(build_blocks([L("A.", 0, 0, 40), L("B.", 0, 30, 40)], "paragraf")) == 1


def test_right_aligned_hud():
    blocks = build_blocks([L("Objective: Find the key", 1500, 50, 400)], "otomatik", (1000, 30, 1910, 120))
    assert blocks[0].align == "right"


def test_place_single_line_keeps_position_and_size():
    blk = build_blocks([L("Quest updated", 20, 800, 170, 24)], "satir")[0]
    p = place_block(blk, "Görev güncellendi", measure, (0, 0, 1920, 1080))
    (x, y, t), = p.lines
    assert (x, y, t) == (20, 800, "Görev güncellendi")
    assert 20 <= p.px <= 25                        # orijinal yüksekliğe yakın
    assert p.rect[0] <= 20 and p.rect[1] <= 800    # orijinali tamamen kapatır


def test_place_paragraph_reflows_into_same_line_count():
    lines = [L("We need to reach the castle", 700, 900, 520, 36),
             L("before the sun goes down.", 730, 942, 460, 36)]
    blk = build_blocks(lines, "otomatik", (300, 880, 1620, 1000))[0]
    p = place_block(blk, "Güneş batmadan önce kaleye ulaşmamız gerekiyor.", measure, (0, 0, 1920, 1080))
    assert len(p.lines) == 2
    # ortalı: iki satırın ortası orijinal bloğun ortasında
    cx = (blk.bbox[0] + blk.bbox[2]) / 2
    for x, _, t in p.lines:
        assert abs((x + measure(t, p.px) / 2) - cx) < 1
    assert p.lines[1][1] - p.lines[0][1] == blk.pitch


def test_long_translation_shrinks_then_wraps():
    blk = Block([L("Quit", 100, 100, 50, 30)])
    p = place_block(blk, "Oyundan çık ve masaüstüne dön", measure, (0, 0, 400, 400))
    assert p.px < 30 * 0.97
    assert all(x + measure(t, p.px) <= 400 for x, _, t in p.lines)


def test_wrap():
    assert wrap("a bb ccc dddd", 7, lambda t: len(t)) == ["a bb", "ccc", "dddd"]


def test_sample_colors_yellow_text_on_dark():
    img = np.zeros((40, 200, 3), dtype=np.uint8)
    img[:] = (20, 30, 40)
    img[15:25, 20:180:3] = (250, 220, 60)       # sarı "yazı" pikselleri
    fg, bg = sample_colors(img, (15, 12, 185, 28))
    assert bg == (20, 30, 40)
    assert fg[0] > 200 and fg[1] > 180 and fg[2] < 120


def test_tracker_detects_new_log_line_but_not_flicker():
    t = RegionTracker()
    a = [L("Wolf attacked you", 0, 0, 100), L("Gold +50", 0, 30, 60)]
    assert t.on_lines(a).kind == "aday"
    assert t.on_lines(a).kind == "yeni"          # ikinci okumada doğrulandı
    flicker = [L("WoIf attacked you", 0, 0, 100), L("Gold +5O", 0, 30, 60)]
    assert t.on_lines(flicker) is None
    b = a[1:] + [L("Quest updated", 0, 60, 90)]
    assert t.on_lines(b).kind == "aday"
    assert t.on_lines(b).kind == "yeni"
    assert t.on_lines([]) is None                # tek boş okuma silmez
    assert t.on_lines([]).kind == "temizle"


def test_tracker_waits_for_typewriter_text_to_finish():
    t = RegionTracker()
    assert t.on_lines([L("I told you not to", 0, 0, 100)]).kind == "aday"
    assert t.on_lines([L("I told you not to come here.", 0, 0, 160)]).kind == "aday"   # hâlâ yazılıyor
    full = [L("I told you not to come here.", 0, 0, 160), L("Go back.", 0, 30, 50)]
    assert t.on_lines(full).kind == "aday"       # ikinci satır geldi
    ev = t.on_lines(full)
    assert ev.kind == "yeni" and len(ev.lines) == 2   # tamamı birlikte, tek seferde


def test_stack_pushes_overlapping_blocks_down_in_order():
    from oyunceviri.modes.ocr.layout import Placed, stack
    a = Placed((100, 100, 400, 170), [(100, 100, "uzun ilk cümle"), (100, 130, "ikinci satıra taştı")], 20,
               (255, 255, 255), (0, 0, 0), "center")
    b = Placed((150, 140, 350, 165), [(150, 140, "Evet.")], 20, (255, 255, 255), (0, 0, 0), "center")
    out = stack([a, b], (0, 0, 1000, 1000))
    assert out[0].rect == a.rect
    assert out[1].rect[1] >= a.rect[3] and out[1].lines[0][1] == 140 + (out[1].rect[1] - 140)
    # alt sınıra taşarsa ikisi birlikte yukarı kalkar, sıra korunur
    out = stack([a, b], (0, 0, 1000, 180))
    assert out[1].rect[3] <= 180 and out[0].rect[3] <= out[1].rect[1]
