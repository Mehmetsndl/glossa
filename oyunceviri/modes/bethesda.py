"""Bethesda Creation Engine: Skyrim (LE/SE/AE/VR), Fallout 4 (ve VR), Starfield.

Yazılar dize tablolarında durur: <eklenti>_<dil>.STRINGS / .DLSTRINGS / .ILSTRINGS
(İngilizce: Skyrim "_english", Fallout 4 / Starfield "_en"). Yeni sürümlerde bu dosyalar
"... - Interface.bsa/.ba2" ya da "... - Localization.ba2" arşivlerinin içindedir.

Glossa arşive dokunmaz: Türkçe tabloyu Data\\Strings içine aynı adla gevşek dosya olarak yazar.
Oyun gevşek dosyayı arşivdekinin yerine kullanır; geri almak için dosyayı silmek yeter.

Dize tablosu (uesp.net "String Table File Format"):
    uint32 sayı, uint32 veri_boyu, sayı x (uint32 kimlik, uint32 göreli_konum), veri
    STRINGS: sıfır sonlu metin; DLSTRINGS/ILSTRINGS: uint32 uzunluk (sıfır dahil) + metin + sıfır
Kodlama: oyun önce UTF-8, olmazsa Windows-1252 dener; Glossa UTF-8 yazar.
"""

from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

from .formats import Format, looks_like_text

STRINGS_RE = re.compile(r"(?i)^(?P<plugin>.+)_(?P<lang>english|en)\.(?P<kind>strings|dlstrings|ilstrings)$")
EXES = {"tesv.exe": "Skyrim", "skyrimse.exe": "Skyrim Special Edition", "skyrimvr.exe": "Skyrim VR",
        "fallout4.exe": "Fallout 4", "fallout4vr.exe": "Fallout 4 VR", "starfield.exe": "Starfield"}


# ------------------------------------------------------------------ dize tabloları


def _dec(b: bytes) -> str:
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("cp1252", errors="replace")


def read_strings(data: bytes, kind: str) -> list[tuple[int, str]]:
    count, size = struct.unpack_from("<II", data, 0)
    base = 8 + count * 8
    if base + size > len(data) + 1:
        raise ValueError("bozuk dize tablosu")
    out = []
    sized = kind.lower() != "strings"
    for i in range(count):
        sid, off = struct.unpack_from("<II", data, 8 + i * 8)
        p = base + off
        if sized:
            n = struct.unpack_from("<I", data, p)[0]
            raw = data[p + 4: p + 4 + n]
            raw = raw[:-1] if raw.endswith(b"\0") else raw
        else:
            end = data.index(b"\0", p)
            raw = data[p:end]
        out.append((sid, _dec(raw)))
    return out


def write_strings(entries: list[tuple[int, str]], kind: str) -> bytes:
    sized = kind.lower() != "strings"
    blob = bytearray()
    offsets: dict[str, int] = {}
    directory = bytearray()
    for sid, text in entries:
        if text not in offsets:              # aynı metni paylaşan kimlikler tek kopya
            offsets[text] = len(blob)
            raw = text.encode("utf-8") + b"\0"
            if sized:
                blob += struct.pack("<I", len(raw))
            blob += raw
        directory += struct.pack("<II", sid, offsets[text])
    return struct.pack("<II", len(entries), len(blob)) + bytes(directory) + bytes(blob)


class StringsFormat(Format):
    name = "bethesda-strings"

    def __init__(self, path: str = ""):
        self.kind = Path(str(path)).suffix.lstrip(".").lower() or "strings"

    def extract(self, data: bytes) -> list[tuple[str, str]]:
        seen = set()
        out = []
        for sid, text in read_strings(data, self.kind):
            key = f"{sid:08X}"
            if key in seen or not looks_like_text(text):
                continue
            seen.add(key)
            out.append((key, text))
        return out

    def apply(self, data: bytes, tr: dict[str, str]) -> bytes:
        entries = [(sid, tr.get(f"{sid:08X}") or text) for sid, text in read_strings(data, self.kind)]
        return write_strings(entries, self.kind)


# ------------------------------------------------------------------ arşivler (sadece okuma)


@dataclass
class ArchiveFile:
    path: str            # arşiv içi yol, "/" ile, küçük harf olabilir
    offset: int
    size: int
    packed: int          # sıkıştırılmış boy (0: sıkıştırılmamış)
    compressed: bool
    extra: dict


class ArchiveError(Exception):
    pass


def _lz4_frame(b: bytes) -> bytes:
    import lz4.frame
    return lz4.frame.decompress(b)


def _lz4_block(b: bytes, n: int) -> bytes:
    import lz4.block
    return lz4.block.decompress(b, uncompressed_size=n)


class Archive:
    """BSA (v103/104/105) ve BA2 (GNRL v1/2/3/7/8) okuyucu."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.files: list[ArchiveFile] = []
        with open(self.path, "rb") as f:
            head = f.read(64)
            if head[:4] == b"BSA\0":
                self._bsa(f)
            elif head[:4] == b"BTDX":
                self._ba2(f, head)
            else:
                raise ArchiveError(f"{self.path.name}: tanınmayan arşiv")

    # --- BSA
    def _bsa(self, f) -> None:
        f.seek(0)
        _, ver, off, aflags, nfolders, nfiles, fold_len, file_len, _ff = struct.unpack("<4sIIIIIIIH", f.read(34))
        if ver not in (103, 104, 105):
            raise ArchiveError(f"BSA sürümü {ver} desteklenmiyor")
        self.kind, self.ver, self.aflags = "bsa", ver, aflags
        f.seek(off)
        rec = 24 if ver == 105 else 16
        folders = []
        for _ in range(nfolders):
            b = f.read(rec)
            count = struct.unpack_from("<I", b, 8)[0]
            folders.append(count)
        entries = []
        for count in folders:
            name = ""
            if aflags & 0x1:
                n = f.read(1)[0]
                name = f.read(n)[:-1].decode("cp1252", errors="replace")
            for _ in range(count):
                _h, size, foff = struct.unpack("<QII", f.read(16))
                entries.append((name, size, foff))
        names = f.read(file_len).split(b"\0") if aflags & 0x2 else [b""] * len(entries)
        default_comp = bool(aflags & 0x4)
        for (folder, size, foff), nm in zip(entries, names):
            comp = default_comp ^ bool(size & 0x40000000)
            size &= 0x3FFFFFFF
            full = (folder.replace("\\", "/") + "/" + nm.decode("cp1252", errors="replace")).strip("/")
            self.files.append(ArchiveFile(full, foff, size, 0, comp, {}))

    # --- BA2
    def _ba2(self, f, head: bytes) -> None:
        ver = struct.unpack_from("<I", head, 4)[0]
        typ = head[8:12]
        nfiles = struct.unpack_from("<I", head, 12)[0]
        name_off = struct.unpack_from("<Q", head, 16)[0]
        self.kind, self.ver = "ba2", ver
        self.method = 0
        pos = 24
        if ver in (2, 3):
            pos += 8
            if ver == 3:
                self.method = struct.unpack_from("<I", head, pos)[0]
                pos += 4
        if typ != b"GNRL":
            return                               # doku arşivleri (DX10) yazı içermez
        f.seek(pos)
        recs = [struct.unpack("<I4sIIQIII", f.read(36)) for _ in range(nfiles)]
        f.seek(name_off)
        names = []
        for _ in range(nfiles):
            n = struct.unpack("<H", f.read(2))[0]
            names.append(f.read(n).decode("cp1252", errors="replace").replace("\\", "/"))
        for (_h, _ext, _d, _fl, off, packed, size, _al), nm in zip(recs, names):
            self.files.append(ArchiveFile(nm, off, size, packed, packed != 0, {}))

    def read(self, af: ArchiveFile) -> bytes:
        with open(self.path, "rb") as f:
            f.seek(af.offset)
            if self.kind == "bsa":
                size = af.size
                if self.aflags & 0x100 and self.ver >= 104:          # gömülü dosya adı
                    n = f.read(1)[0]
                    f.read(n)
                    size -= n + 1
                if not af.compressed:
                    return f.read(size)
                orig = struct.unpack("<I", f.read(4))[0]
                data = f.read(size - 4)
                out = _lz4_frame(data) if self.ver == 105 else zlib.decompress(data)
                return out[:orig]
            if not af.compressed:
                return f.read(af.size)
            data = f.read(af.packed)
            if self.ver == 3 and self.method == 3:
                return _lz4_block(data, af.size)
            return zlib.decompress(data)


def find_strings(data_dir: Path, log=print, skip: set[Path] | frozenset = frozenset()) -> dict[str, tuple[str, object]]:
    """İngilizce dize tabloları: {dosya_adı_küçük: ("gevsek", yol) | ("arsiv", (Archive, ArchiveFile))}.
    Gevşek dosya arşivdekini geçersiz kıldığı için öncelik onda."""
    found: dict[str, tuple[str, object]] = {}
    for arc_path in sorted(list(data_dir.glob("*.bsa")) + list(data_dir.glob("*.ba2"))):
        try:
            arc = Archive(arc_path)
        except (ArchiveError, OSError, struct.error) as e:
            log(f"  - {arc_path.name}: okunamadı ({e})")
            continue
        for af in arc.files:
            name = af.path.rsplit("/", 1)[-1]
            if af.path.lower().startswith("strings/") and STRINGS_RE.match(name):
                found[name.lower()] = ("arsiv", (arc, af))
    sdir = data_dir / "Strings"
    if sdir.is_dir():
        for p in sdir.iterdir():
            if p.is_file() and STRINGS_RE.match(p.name) and p not in skip:
                found[p.name.lower()] = ("gevsek", p)
    return found
