"""Çeviri paketi (.glossa; eski adı .ocpaket).

Pakette oyunun ORİJİNAL METNİ YOKTUR. Her satır için orijinal metnin normalleştirilmiş
halinin parmak izi (SHA-1'in ilk 16 karakteri) ve Türkçe çevirisi bulunur. Paketi içe
aktaran kişinin programı, kendi oyunundaki (ya da ekranda okuduğu) metnin parmak izini
hesaplar ve eşleşen çeviriyi kullanır. Böylece oyun şirketinin metni dağıtılmaz, paketler
de küçük olur.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import re
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import __version__

FORMAT = 1
EXT = ".glossa"
EXTS = (".glossa", ".ocpaket")      # eski uzantı da açılır
MAX_ENTRIES = 400_000
_NORM = re.compile(r"[^0-9a-zçğıöşü]+")


def norm(s: str) -> str:
    return _NORM.sub("", s.lower())


def key(source: str) -> str:
    """Orijinal metnin parmak izi. OCR ve dosya metni aynı parmak izini verir."""
    n = norm(source)
    return hashlib.sha1(n.encode("utf-8")).hexdigest()[:16] if len(n) >= 2 else ""


class PackError(Exception):
    pass


@dataclass
class Pack:
    game: str
    entries: dict[str, str]                      # parmak izi -> çeviri
    appid: str = ""
    engine: str = ""
    author: str = ""
    notes: str = ""
    created: str = field(default_factory=lambda: time.strftime("%Y-%m-%d"))
    src_lang: str = "en"
    dst_lang: str = "tr"
    model: str = ""
    reviewed: int = 0                            # elle düzeltilmiş satır sayısı
    glossary: list[list[str]] = field(default_factory=list)
    version: str = __version__

    @property
    def id(self) -> str:
        h = hashlib.sha1(json.dumps(sorted(self.entries.items()), ensure_ascii=False).encode()).hexdigest()
        return h[:10]

    def meta(self) -> dict:
        return {"format": FORMAT, "id": self.id, "game": self.game, "appid": self.appid, "engine": self.engine,
                "author": self.author, "notes": self.notes, "created": self.created, "src_lang": self.src_lang,
                "dst_lang": self.dst_lang, "model": self.model, "reviewed": self.reviewed,
                "entries": len(self.entries), "version": self.version}

    def to_bytes(self) -> bytes:
        data = dict(self.meta(), translations=self.entries, glossary=self.glossary)
        return gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)

    @classmethod
    def from_bytes(cls, raw: bytes) -> "Pack":
        try:
            data = json.loads(gzip.decompress(raw).decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError) as e:
            raise PackError("Bu dosya geçerli bir çeviri paketi değil.") from e
        validate(data)
        return cls(game=data["game"], entries=data["translations"], appid=str(data.get("appid") or ""),
                   engine=data.get("engine", ""), author=data.get("author", ""), notes=data.get("notes", ""),
                   created=data.get("created", ""), src_lang=data.get("src_lang", "en"),
                   dst_lang=data.get("dst_lang", "tr"), model=data.get("model", ""),
                   reviewed=int(data.get("reviewed", 0)), glossary=data.get("glossary", []),
                   version=data.get("version", ""))

    def save(self, path: Path) -> Path:
        path = Path(path)
        if path.suffix != EXT:
            path = path.with_suffix(EXT)
        path.write_bytes(self.to_bytes())
        return path


_HEX16 = re.compile(r"^[0-9a-f]{16}$")


def validate(data: dict) -> None:
    """Topluluktan gelen paketleri de denetler: biçim, boyut, sadece parmak izi + çeviri."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise PackError("Paket biçimi desteklenmiyor (programı güncelle).")
    tr = data.get("translations")
    if not isinstance(tr, dict) or not tr:
        raise PackError("Pakette çeviri yok.")
    if len(tr) > MAX_ENTRIES:
        raise PackError("Paket çok büyük.")
    for k, v in tr.items():
        if not _HEX16.match(k) or not isinstance(v, str) or len(v) > 4000:
            raise PackError("Pakette geçersiz satır var.")
    if not isinstance(data.get("game"), str) or not data["game"].strip() or len(data["game"]) > 120:
        raise PackError("Pakette oyun adı yok.")
    g = data.get("glossary", [])
    if not isinstance(g, list) or len(g) > 5000 or any(
            not isinstance(r, list) or len(r) > 3 or not all(isinstance(x, str) and len(x) < 200 for x in r) for r in g):
        raise PackError("Pakette geçersiz sözlük var.")


# ------------------------------------------------------------------ profilden paket yap

def collect(profile: Path) -> tuple[dict[str, str], int]:
    """Profildeki tüm çevirileri toplar: elle düzeltmeler > çeviri tablosu > önbellek."""
    entries: dict[str, str] = {}
    reviewed = 0
    db = profile / "onbellek.sqlite"
    if db.exists():
        con = sqlite3.connect(db)
        try:
            for src, dst in con.execute("SELECT kaynak, hedef FROM ceviri"):
                k = key(src)
                if k and dst and dst != src:
                    entries[k] = dst
        finally:
            con.close()
    table = profile / "ceviri_tablosu.csv"
    if table.exists():
        with open(table, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                k = key(r.get("orijinal", ""))
                if k and r.get("ceviri"):
                    entries[k] = r["ceviri"]
    from ..translate.glossary import load_overrides
    for src, dst in load_overrides(profile / "elle.csv").items():
        k = key(src)
        if k:
            entries[k] = dst
            reviewed += 1
    return entries, reviewed


def build(profile: Path, game: str, **meta) -> Pack:
    entries, reviewed = collect(Path(profile))
    if not entries:
        raise PackError("Bu oyun için henüz paylaşılacak çeviri yok.")
    from ..translate.glossary import Glossary
    glossary = [[t.source, t.target, t.note] for t in Glossary.load(Path(profile) / "sozluk.csv").terms][:5000]
    return Pack(game=game, entries=entries, reviewed=reviewed, glossary=glossary, **meta)


# ------------------------------------------------------------------ içe aktar

def install(pack: Pack, profile: Path) -> Path:
    """Paketi profile kurar. Çevirmen bu çevirileri kendiliğinden kullanır."""
    d = Path(profile) / "topluluk"
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{pack.id}.json"
    out.write_text(json.dumps(dict(pack.meta(), translations=pack.entries), ensure_ascii=False), encoding="utf-8")
    # sözlüğe olmayan terimleri ekle
    if pack.glossary:
        g = Path(profile) / "sozluk.csv"
        existing = g.read_text(encoding="utf-8-sig") if g.exists() else "ingilizce,turkce,not\n"
        have = {line.split(",", 1)[0].strip().lower() for line in existing.splitlines()}
        add = [r for r in pack.glossary if r and r[0].strip().lower() not in have]
        if add:
            buf = existing.rstrip("\n") + "\n"
            from io import StringIO
            s = StringIO()
            csv.writer(s).writerows(add)
            g.write_text(buf + s.getvalue(), encoding="utf-8-sig")
    return out


def installed(profile: Path) -> list[dict]:
    d = Path(profile) / "topluluk"
    out = []
    for f in sorted(d.glob("*.json")) if d.exists() else []:
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
            m.pop("translations", None)
            m["_file"] = str(f)
            out.append(m)
        except (OSError, ValueError):
            continue
    return out


def load_entries(profile: Path) -> dict[str, str]:
    """Profile kurulu tüm topluluk paketlerinin çevirileri (sonradan kurulan önceliklidir)."""
    d = Path(profile) / "topluluk"
    merged: dict[str, str] = {}
    files = sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime) if d.exists() else []
    for f in files:
        try:
            merged.update(json.loads(f.read_text(encoding="utf-8")).get("translations", {}))
        except (OSError, ValueError):
            continue
    return merged


def uninstall(profile: Path, pack_id: str) -> None:
    f = Path(profile) / "topluluk" / f"{pack_id}.json"
    f.unlink(missing_ok=True)
