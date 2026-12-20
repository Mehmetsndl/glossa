"""Ekran hafızası, oyun dosyalarından hazır çeviriler ve açık oyun klasörü bulma."""

from pathlib import PureWindowsPath as P

import numpy as np

from oyunceviri.modes.ocr.layout import Block, Line
from oyunceviri.modes.ocr.memory import KnownStrings, ScreenMemory
from oyunceviri.modes.ocr.pipeline import Pipeline
from oyunceviri.procs import game_folder


def frame(menu: list[str], bg_shift: int = 0) -> np.ndarray:
    """Yazılar sabit, arka plan her karede farklı (hareketli menü arka planı)."""
    img = np.zeros((400, 600, 3), np.uint8)
    img[:] = (40 + bg_shift % 30, 50, 70)
    img[300:, :] = (20 + bg_shift % 40, 30, 30)           # yazı olmayan yerde hareket
    for i, t in enumerate(menu):
        y = 40 + i * 50
        for j, ch in enumerate(t):                         # her harf için basit bir desen
            x = 30 + j * 12
            img[y:y + 20, x:x + 8] = (240, 240, 230) if ord(ch) % 2 else (200, 200, 200)
            img[y + (ord(ch) % 15):y + (ord(ch) % 15) + 3, x:x + 8] = (40, 50, 70)
    return img


def blocks_for(menu):
    return [Block([Line(t, 30, 40 + i * 50, 30 + len(t) * 12, 60 + i * 50)]) for i, t in enumerate(menu)]


MAIN = ["Play", "Settings", "Profile", "Quit"]
SETTINGS = ["Graphics", "Audio", "Controls", "Back"]


def test_memory_recognises_screen_despite_moving_background(tmp_path):
    m = ScreenMemory(tmp_path / "h.pkl")
    a = m.add(frame(MAIN), (0, 0), blocks_for(MAIN), ["Oyna", "Ayarlar", "Profil", "Çık"])
    b = m.add(frame(SETTINGS), (0, 0), blocks_for(SETTINGS), ["Grafik", "Ses", "Kontroller", "Geri"])
    assert m.match(frame(MAIN, bg_shift=17), (0, 0)) is a
    assert m.match(frame(SETTINGS, bg_shift=29), (0, 0)) is b
    assert m.match(frame(["Loading..."]), (0, 0)) is None
    # diske yazılıp geri okunur
    m2 = ScreenMemory(tmp_path / "h.pkl")
    assert len(m2) == 2 and m2.match(frame(MAIN, 5), (0, 0)).translations[0] == "Oyna"


class CountingEngine:
    name = "sahte"

    def __init__(self):
        self.calls = 0

    def recognize(self, img):
        self.calls += 1
        return []


class NoTranslator:
    def translate_many(self, texts, context=None, **kw):
        raise AssertionError("çeviri motoruna gidilmemeli")


def test_pipeline_returns_known_screen_without_ocr(tmp_path):
    eng = CountingEngine()
    mem = ScreenMemory(tmp_path / "h.pkl")
    mem.add(frame(MAIN), (0, 0), blocks_for(MAIN), ["Oyna", "Ayarlar", "Profil", "Çık"])
    p = Pipeline(eng, NoTranslator(), memory=mem)
    res = p.process_screen(frame(MAIN, 9), (0, 0), (0, 0, 600, 400))
    assert res.from_memory and res.translations[0] == "Oyna" and eng.calls == 0
    # otomatik kontrol: ayarlara geçince temizle, ana menüye dönünce yeniden göster
    shown = res.snap_id
    assert p.check_screen(frame(MAIN, 3), (0, 0), None, shown) is None
    gone = p.check_screen(frame(["Loading..."]), (0, 0), None, shown)
    assert gone.kind == "temizle"
    back = p.check_screen(frame(MAIN, 21), (0, 0), None, 0)
    assert back.kind == "ekran" and back.snap_id == shown


def test_known_strings_tolerate_ocr_errors():
    k = KnownStrings({"Press any key to continue": "Devam etmek için bir tuşa bas",
                      "Settings": "Ayarlar", "Quest updated: The Lost Ring": "Görev güncellendi: Kayıp Yüzük"})
    assert k.lookup("settings") == "Ayarlar"
    assert k.lookup("Press any kev to contlnue") == "Devam etmek için bir tuşa bas"
    assert k.lookup("Quest updated: The L0st Ring") == "Görev güncellendi: Kayıp Yüzük"
    assert k.lookup("Something else entirely") is None
    assert k.lookup("Setings") == "Ayarlar"       # tek harf eksik/yanlış OCR
    assert k.lookup("Sett") is None               # çok kısa: sadece birebir eşleşme
    assert KnownStrings({"Map": "Harita"}).lookup("Mop") is None


def test_pipeline_prefers_known_strings():
    class T:
        def __init__(self):
            self.got = []

        def translate_many(self, texts, context=None, **kw):
            self.got += texts
            return ["TR " + t for t in texts]

    t = T()
    p = Pipeline(CountingEngine(), t, known=KnownStrings({"Settings": "Ayarlar"}))
    assert p.translate(["Settlngs", "Wolf attacked you"]) == ["Ayarlar", "TR Wolf attacked you"]
    assert t.got == ["Wolf attacked you"]


def test_game_folder_from_exe():
    assert game_folder(P(r"D:\SteamLibrary\steamapps\common\Hollow Path\bin\x64\game.exe")) == \
        P(r"D:\SteamLibrary\steamapps\common\Hollow Path")
    assert game_folder(P(r"C:\Program Files\Epic Games\Arena\Arena\Binaries\Win64\Arena-Win64-Shipping.exe")) == \
        P(r"C:\Program Files\Epic Games\Arena")
    assert game_folder(P(r"E:\Oyunlar\Indie\Indie.exe")) == P(r"E:\Oyunlar\Indie")
    assert game_folder(P(r"E:\Oyunlar\UGame\UGame\Binaries\Win64\UGame-Win64-Shipping.exe")) == P(r"E:\Oyunlar\UGame")
