"""Unreal Engine .locres (dil dosyası) okuma/yazma.

Desteklenen sürümler: Legacy, Compact, Optimized, Optimized_CityHash64_UTF16.
Anahtar ve ad alanı hash'leri dosyadan okunduğu gibi korunur; sadece çeviri
metinleri değişir. Böylece oyun dosyayı orijinali gibi kabul eder.
"""

from __future__ import annotations

import io
import struct
from dataclasses import dataclass, field

MAGIC = bytes([0x0E, 0x14, 0x74, 0x75, 0x67, 0x4A, 0x03, 0xFC,
               0x4A, 0x15, 0x90, 0x9D, 0xC3, 0x37, 0x7F, 0x1B])

LEGACY, COMPACT, OPTIMIZED, OPTIMIZED_CITYHASH = 0, 1, 2, 3
VERSION_NAMES = {0: "Legacy", 1: "Compact", 2: "Optimized", 3: "Optimized_CityHash64_UTF16"}


class LocresError(Exception):
    pass


@dataclass
class Entry:
    key: str
    value: str
    source_hash: int
    key_hash: int | None = None


@dataclass
class Namespace:
    name: str
    entries: list[Entry] = field(default_factory=list)
    name_hash: int | None = None


class _Reader:
    def __init__(self, data: bytes):
        self.f = io.BytesIO(data)
        self.size = len(data)

    def read(self, n: int) -> bytes:
        b = self.f.read(n)
        if len(b) != n:
            raise LocresError("Dosya beklenenden kısa (bozuk .locres?)")
        return b

    def u8(self) -> int:
        return self.read(1)[0]

    def i32(self) -> int:
        return struct.unpack("<i", self.read(4))[0]

    def u32(self) -> int:
        return struct.unpack("<I", self.read(4))[0]

    def i64(self) -> int:
        return struct.unpack("<q", self.read(8))[0]

    def fstring(self) -> str:
        n = self.i32()
        if n == 0:
            return ""
        if n > 0:
            if n > self.size:
                raise LocresError("Geçersiz metin uzunluğu")
            return self.read(n).decode("latin-1").rstrip("\0")
        n = -n
        if n * 2 > self.size:
            raise LocresError("Geçersiz metin uzunluğu")
        return self.read(n * 2).decode("utf-16-le", errors="replace").rstrip("\0")


class _Writer:
    def __init__(self):
        self.f = io.BytesIO()

    def tell(self) -> int:
        return self.f.tell()

    def raw(self, b: bytes):
        self.f.write(b)

    def u8(self, v: int):
        self.f.write(bytes([v]))

    def i32(self, v: int):
        self.f.write(struct.pack("<i", v))

    def u32(self, v: int):
        self.f.write(struct.pack("<I", v & 0xFFFFFFFF))

    def i64(self, v: int):
        self.f.write(struct.pack("<q", v))

    def fstring(self, s: str, force_unicode: bool = False):
        if s == "" and not force_unicode:
            self.i32(0)
            return
        s0 = s + "\0"
        if not force_unicode and all(ord(c) < 128 for c in s0):
            b = s0.encode("ascii")
            self.i32(len(b))
            self.raw(b)
        else:
            b = s0.encode("utf-16-le")
            self.i32(-(len(b) // 2))
            self.raw(b)

    def getvalue(self) -> bytes:
        return self.f.getvalue()


class LocresFile:
    def __init__(self):
        self.version = COMPACT
        self.namespaces: list[Namespace] = []

    # ---------------------------------------------------------- okuma
    @classmethod
    def from_bytes(cls, data: bytes) -> "LocresFile":
        self = cls()
        r = _Reader(data)
        if data[:16] == MAGIC:
            r.read(16)
            self.version = r.u8()
            if self.version > OPTIMIZED_CITYHASH:
                raise LocresError(f"Bilinmeyen .locres sürümü: {self.version}")
        else:
            self.version = LEGACY
        strings: list[str] | None = None
        if self.version >= COMPACT:
            offset = r.i64()
            here = r.f.tell()
            if not (0 < offset < len(data)):
                raise LocresError("Geçersiz metin tablosu konumu")
            r.f.seek(offset)
            count = r.i32()
            strings = []
            for _ in range(count):
                strings.append(r.fstring())
                if self.version >= OPTIMIZED:
                    r.i32()  # refcount
            r.f.seek(here)
        if self.version >= OPTIMIZED:
            r.u32()  # toplam kayıt sayısı
        ns_count = r.u32()
        for _ in range(ns_count):
            ns_hash = r.u32() if self.version >= OPTIMIZED else None
            ns = Namespace(r.fstring(), name_hash=ns_hash)
            key_count = r.u32()
            for _ in range(key_count):
                key_hash = r.u32() if self.version >= OPTIMIZED else None
                key = r.fstring()
                src_hash = r.u32()
                if self.version >= COMPACT:
                    idx = r.i32()
                    if strings is None or not (0 <= idx < len(strings)):
                        raise LocresError("Geçersiz metin indeksi")
                    value = strings[idx]
                else:
                    value = r.fstring()
                ns.entries.append(Entry(key, value, src_hash, key_hash))
            self.namespaces.append(ns)
        return self

    # ---------------------------------------------------------- yazma
    def to_bytes(self) -> bytes:
        w = _Writer()
        if self.version == LEGACY:
            w.u32(len(self.namespaces))
            for ns in self.namespaces:
                w.fstring(ns.name, force_unicode=True)
                w.u32(len(ns.entries))
                for e in ns.entries:
                    w.fstring(e.key)
                    w.u32(e.source_hash)
                    w.fstring(e.value)
            return w.getvalue()

        w.raw(MAGIC)
        w.u8(self.version)
        offset_pos = w.tell()
        w.i64(0)
        if self.version >= OPTIMIZED:
            w.u32(0)
        w.u32(len(self.namespaces))
        table: dict[str, list[int]] = {}   # metin -> [indeks, refcount]
        total = 0
        for ns in self.namespaces:
            if self.version >= OPTIMIZED:
                if ns.name_hash is None:
                    raise LocresError("Optimized sürüm için ad alanı hash'i eksik")
                w.u32(ns.name_hash)
            w.fstring(ns.name)
            w.u32(len(ns.entries))
            for e in ns.entries:
                if self.version >= OPTIMIZED:
                    if e.key_hash is None:
                        raise LocresError("Optimized sürüm için anahtar hash'i eksik")
                    w.u32(e.key_hash)
                w.fstring(e.key)
                w.u32(e.source_hash)
                slot = table.get(e.value)
                if slot is None:
                    slot = table[e.value] = [len(table), 0]
                slot[1] += 1
                w.i32(slot[0])
                total += 1
        table_pos = w.tell()
        w.i32(len(table))
        for text, (_, ref) in table.items():
            w.fstring(text)
            if self.version >= OPTIMIZED:
                w.i32(ref)
        data = bytearray(w.getvalue())
        struct.pack_into("<q", data, offset_pos, table_pos)
        if self.version >= OPTIMIZED:
            struct.pack_into("<I", data, offset_pos + 8, total)
        return bytes(data)

    # ---------------------------------------------------------- yardımcılar
    def items(self):
        for ns in self.namespaces:
            for e in ns.entries:
                yield ns.name, e

    def __len__(self) -> int:
        return sum(len(ns.entries) for ns in self.namespaces)
