import struct
import zlib

import lz4.block
import lz4.frame
import pytest

from oyunceviri.detect import detect
from oyunceviri.modes import file_patch
from oyunceviri.modes.bethesda import Archive, StringsFormat, read_strings, write_strings

ENTRIES = [(1, "Iron Sword"), (2, "A simple blade."), (3, "Iron Sword"), (0x10, "Whiterun")]


def test_strings_roundtrip_all_kinds():
    for kind in ("strings", "dlstrings", "ilstrings"):
        data = write_strings(ENTRIES, kind)
        assert read_strings(data, kind) == ENTRIES
        fmt = StringsFormat("x." + kind)
        got = dict(fmt.extract(data))
        assert got == {"00000001": "Iron Sword", "00000002": "A simple blade.", "00000003": "Iron Sword",
                       "00000010": "Whiterun"}
        out = fmt.apply(data, {"00000001": "Demir Kılıç", "00000010": "Akağaç"})
        assert dict(read_strings(out, kind)) == {1: "Demir Kılıç", 2: "A simple blade.", 3: "Iron Sword",
                                                 0x10: "Akağaç"}


def test_cp1252_original_is_read():
    data = struct.pack("<II", 1, 6) + struct.pack("<II", 7, 0) + "Café".encode("cp1252") + b"\0"
    assert read_strings(data, "strings") == [(7, "Café")]


def _bsa(files: dict[str, bytes], ver: int, compress: bool) -> bytes:
    folders: dict[str, list[tuple[str, bytes]]] = {}
    for path, data in files.items():
        d, n = path.rsplit("/", 1)
        folders.setdefault(d, []).append((n, data))
    flags = 0x1 | 0x2 | (0x4 if compress else 0)
    names = b"".join(n.encode() + b"\0" for d in folders for n, _ in folders[d])
    fold_names_len = sum(len(d) + 1 for d in folders)
    rec = 24 if ver == 105 else 16
    header_len = 36
    folder_recs_len = rec * len(folders)
    folder_blocks_len = sum(1 + len(d) + 1 + 16 * len(v) for d, v in folders.items())
    data_start = header_len + folder_recs_len + folder_blocks_len + len(names)
    head = struct.pack("<4sIIIIIIIHH", b"BSA\0", ver, 36, flags, len(folders), len(files), fold_names_len,
                       len(names), 0, 0)
    blobs, frecs, blocks = b"", b"", b""
    for d, items in folders.items():
        frecs += struct.pack("<QII", 0, len(items), 0) + (b"\0" * 8 if ver == 105 else b"")
        blocks += bytes([len(d) + 1]) + d.encode() + b"\0"
        for n, data in items:
            if compress:
                packed = lz4.frame.compress(data) if ver == 105 else zlib.compress(data)
                body = struct.pack("<I", len(data)) + packed
            else:
                body = data
            blocks += struct.pack("<QII", 0, len(body), data_start + len(blobs))
            blobs += body
    return head + frecs + blocks + names + blobs


def _ba2(files: dict[str, bytes], ver: int, method: int = 0) -> bytes:
    head_len = 24 + (8 if ver in (2, 3) else 0) + (4 if ver == 3 else 0)
    data_start = head_len + 36 * len(files)
    blobs, recs = b"", b""
    for path, data in files.items():
        packed = lz4.block.compress(data, store_size=False) if method == 3 else zlib.compress(data)
        recs += struct.pack("<I4sIIQIII", 0, b"strs", 0, 0, data_start + len(blobs), len(packed), len(data), 0xBAADF00D)
        blobs += packed
    name_off = data_start + len(blobs)
    names = b"".join(struct.pack("<H", len(p)) + p.encode() for p in files)
    head = struct.pack("<4sI4sIQ", b"BTDX", ver, b"GNRL", len(files), name_off)
    if ver in (2, 3):
        head += struct.pack("<Q", 1)
        if ver == 3:
            head += struct.pack("<I", method)
    return head + recs + blobs + names


@pytest.mark.parametrize("kind,ver,arg", [("bsa", 104, True), ("bsa", 105, True), ("bsa", 105, False),
                                          ("ba2", 1, 0), ("ba2", 8, 0), ("ba2", 3, 3)])
def test_archive_readers(tmp_path, kind, ver, arg):
    s = write_strings(ENTRIES, "strings")
    files = {"strings/skyrim_english.strings": s, "interface/x.swf": b"SWF" * 10}
    raw = _bsa(files, ver, arg) if kind == "bsa" else _ba2(files, ver, arg)
    p = tmp_path / f"t.{kind}"
    p.write_bytes(raw)
    arc = Archive(p)
    byname = {f.path.lower(): f for f in arc.files}
    assert arc.read(byname["strings/skyrim_english.strings"]) == s
    assert arc.read(byname["interface/x.swf"]) == b"SWF" * 10


def test_skyrim_se_end_to_end(tmp_path):
    root = tmp_path / "Skyrim Special Edition"
    (root / "Data").mkdir(parents=True)
    (root / "SkyrimSE.exe").write_bytes(b"MZ")
    s = write_strings([(1, "Iron Sword"), (2, "Whiterun")], "strings")
    il = write_strings([(5, "Hello, traveler.")], "ilstrings")
    (root / "Data" / "Skyrim - Interface.bsa").write_bytes(
        _bsa({"strings/skyrim_english.strings": s, "strings/skyrim_english.ilstrings": il}, 105, True))
    info = detect(root)
    assert info.engine == "bethesda" and info.readable and info.recommended_mode() == "dosya"
    prof = tmp_path / "profil"
    cfg = {"ceviri": {"kaynak_dil": "en", "hedef_dil": "tr"}, "yama": {}}
    assert file_patch.extract(info, cfg, prof, lambda *_: None) == 3
    rows = file_patch.read_table(prof / file_patch.TABLE_NAME)
    tr = {"Iron Sword": "Demir Kılıç", "Whiterun": "Akağaç", "Hello, traveler.": "Merhaba, yolcu."}
    for r in rows:
        r["ceviri"] = tr[r["orijinal"]]
    file_patch.write_table(prof / file_patch.TABLE_NAME, rows)
    file_patch.apply(info, cfg, prof, lambda *_: None)
    out = root / "Data" / "Strings" / "skyrim_english.strings"
    assert dict(read_strings(out.read_bytes(), "strings")) == {1: "Demir Kılıç", 2: "Akağaç"}
    assert dict(read_strings((root / "Data" / "Strings" / "skyrim_english.ilstrings").read_bytes(), "ilstrings")) \
        == {5: "Merhaba, yolcu."}
    assert file_patch.is_applied(prof)
    # yeniden çıkarınca kendi yazdığımız Türkçe dosyayı kaynak sanmamalı
    file_patch.extract(detect(root), cfg, prof, lambda *_: None)
    assert {r["orijinal"] for r in file_patch.read_table(prof / file_patch.TABLE_NAME)} == set(tr)
    file_patch.restore(info, prof, lambda *_: None)
    assert not out.exists() and not file_patch.is_applied(prof)
