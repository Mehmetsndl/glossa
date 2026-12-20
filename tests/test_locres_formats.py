""".locres ve diğer dil dosyası biçimleri için gidiş-dönüş testleri.

.locres örnek dosyaları, UnrealLocres (C#) projesinin Save() mantığı birebir taklit
edilerek bağımsız olarak üretilir; böylece okuyucumuz kendi yazıcısıyla değil,
gerçek biçimle test edilir.
"""

import json
import struct
import zlib

import pytest

from oyunceviri.modes.formats import CsvFormat, JsonFormat, KvFormat, PoFormat, looks_like_text
from oyunceviri.modes.locres import MAGIC, LocresFile


def _fstr(s: str) -> bytes:
    if s == "":
        return struct.pack("<i", 0)
    s0 = s + "\0"
    if all(ord(c) < 128 for c in s0):
        return struct.pack("<i", len(s0)) + s0.encode("ascii")
    b = s0.encode("utf-16-le")
    return struct.pack("<i", -(len(b) // 2)) + b


def build_locres(version: int, data: list[tuple[str, list[tuple[str, str]]]]) -> bytes:
    """UnrealLocres LocresFile.Save() ile aynı düzende bağımsız bir .locres üretir."""
    h = lambda s: zlib.crc32(s.encode("utf-16-le")) & 0xFFFFFFFF  # noqa: E731 - hash değeri önemsiz, korunmalı
    if version == 0:
        out = struct.pack("<i", len(data))
        for ns, items in data:
            b = (ns + "\0").encode("utf-16-le")
            out += struct.pack("<i", -(len(b) // 2)) + b + struct.pack("<i", len(items))
            for k, v in items:
                out += _fstr(k) + struct.pack("<I", h(v)) + _fstr(v)
        return out
    head = MAGIC + bytes([version])
    body = b""
    if version >= 2:
        body += struct.pack("<i", sum(len(i) for _, i in data))
    body += struct.pack("<i", len(data))
    table: list[list] = []
    for ns, items in data:
        if version >= 2:
            body += struct.pack("<I", h(ns))
        body += _fstr(ns) + struct.pack("<i", len(items))
        for k, v in items:
            if version >= 2:
                body += struct.pack("<I", h(k))
            body += _fstr(k) + struct.pack("<I", h(v))
            idx = next((i for i, e in enumerate(table) if e[0] == v), None)
            if idx is None:
                idx = len(table)
                table.append([v, 0])
            table[idx][1] += 1
            body += struct.pack("<i", idx)
    offset = len(head) + 8 + len(body)
    tbl = struct.pack("<i", len(table))
    for v, ref in table:
        tbl += _fstr(v) + (struct.pack("<i", ref) if version >= 2 else b"")
    return head + struct.pack("<q", offset) + body + tbl


SAMPLE = [
    ("", [("MainMenu_Play", "Play"), ("MainMenu_Quit", "Quit"), ("Dup", "Play")]),
    ("UI", [("Hint", "Press {0} to interact"), ("Empty", ""), ("Uni", "Café")]),
]


@pytest.mark.parametrize("version", [0, 1, 2, 3])
def test_locres_roundtrip(version):
    raw = build_locres(version, SAMPLE)
    f = LocresFile.from_bytes(raw)
    assert f.version == version
    got = [(ns, e.key, e.value) for ns, e in f.items()]
    assert got == [(ns, k, v) for ns, items in SAMPLE for k, v in items]
    # değiştirmeden yazınca birebir aynı dosya çıkmalı (Legacy hariç: ad alanı kodlaması aynı)
    assert f.to_bytes() == raw
    # Türkçe karakterle değiştir, tekrar oku
    for ns, e in f.items():
        if e.key == "MainMenu_Play":
            e.value = "Oyna"
        if e.key == "Hint":
            e.value = "Etkileşim için {0} tuşuna bas: ğüşıöçİ"
    f2 = LocresFile.from_bytes(f.to_bytes())
    vals = {e.key: e.value for _, e in f2.items()}
    assert vals["MainMenu_Play"] == "Oyna"
    assert vals["Dup"] == "Play"
    assert vals["Hint"].endswith("ğüşıöçİ")
    # hash'ler korunmalı
    for (_, a), (_, b) in zip(f.items(), f2.items()):
        assert (a.key_hash, a.source_hash) == (b.key_hash, b.source_hash)


def test_looks_like_text():
    assert looks_like_text("Play")
    assert looks_like_text("Press E to open")
    assert not looks_like_text("ui_button_play")
    assert not looks_like_text("MAX_HP")
    assert not looks_like_text("#ff00aa")
    assert not looks_like_text("playerName")


def test_json_roundtrip():
    src = {"menu": {"play": "Play", "id": "ui_btn_play", "items": ["Sword", "Shield"]}, "n": 3}
    data = json.dumps(src, indent=4).encode()
    fmt = JsonFormat()
    entries = dict(fmt.extract(data))
    assert entries == {"/menu/play": "Play", "/menu/items/0": "Sword", "/menu/items/1": "Shield"}
    out = json.loads(fmt.apply(data, {"/menu/play": "Oyna", "/menu/items/1": "Kalkan"}))
    assert out["menu"] == {"play": "Oyna", "id": "ui_btn_play", "items": ["Sword", "Kalkan"]}
    assert fmt.apply(data, {}).decode().startswith('{\n    "menu"')


def test_csv_roundtrip_with_bom_and_quotes():
    text = '﻿"key","English","French"\r\n"menu_play","Play","Jouer"\r\n"hint","Hello, world","Salut"\r\n'
    data = text.encode("utf-8")
    fmt = CsvFormat()
    entries = fmt.extract(data)
    assert entries == [("1:menu_play", "Play"), ("2:hint", "Hello, world")]
    out = fmt.apply(data, {"1:menu_play": "Oyna", "2:hint": "Merhaba, dünya"}).decode("utf-8")
    assert out.startswith("﻿")
    assert '"menu_play","Oyna","Jouer"\r\n' in out
    assert '"Merhaba, dünya"' in out


def test_po_roundtrip():
    po = ('msgid ""\nmsgstr ""\n"Language: en\\n"\n\n'
          '#: ui.c\nmsgctxt "menu"\nmsgid "Play"\nmsgstr ""\n\n'
          'msgid "Long"\nmsgstr ""\n"Hello "\n"world"\n\n'
          'msgid "one"\nmsgid_plural "many"\nmsgstr[0] ""\nmsgstr[1] ""\n')
    fmt = PoFormat()
    entries = fmt.extract(po.encode())
    assert entries == [("menu\x04Play", "Play"), ("Long", "Hello world")]
    out = fmt.apply(po.encode(), {"menu\x04Play": "Oyna", "Long": 'Merhaba "dünya"'}).decode()
    assert 'msgctxt "menu"\nmsgid "Play"\nmsgstr "Oyna"' in out
    assert 'msgstr "Merhaba \\"dünya\\""\n\nmsgid "one"' in out
    assert 'msgstr[1] ""' in out


def test_kv_and_valve():
    ini = "[Menu]\nPlay=Play\n; comment\nQuit = \"Quit game\"\nVolume=0.5\n"
    fmt = KvFormat()
    entries = fmt.extract(ini.encode())
    assert entries == [("1:Play", "Play"), ("3:Quit", "Quit game")]
    out = fmt.apply(ini.encode(), {"1:Play": "Oyna", "3:Quit": "Oyundan çık"}).decode()
    assert out == "[Menu]\nPlay=Oyna\n; comment\nQuit = \"Oyundan çık\"\nVolume=0.5\n"

    valve = '"lang"\n{\n"Tokens"\n{\n"HUD_Ammo"\t"Ammo: %s1"\n"[english]HUD_Ammo"\t"Ammo: %s1"\n}\n}\n'
    entries = fmt.extract(valve.encode())
    assert entries == [("4:HUD_Ammo", "Ammo: %s1")]
    out = fmt.apply(valve.encode(), {"4:HUD_Ammo": 'Cephane: "%s1"'}).decode()
    assert '"HUD_Ammo"\t"Cephane: \\"%s1\\""' in out


def test_kv_rejects_non_language_file():
    assert KvFormat().extract(b"This is a readme.\nIt has prose lines.\nNothing else.\n") == []
