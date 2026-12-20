"""Terim sözlüğü (sozluk.csv) ve elle düzeltilmiş çeviriler (elle.csv).

sozluk.csv:  ingilizce,turkce,not
    Stamina,Dayanıklılık,
    Arthur,Arthur,isim - çevirme
    Health Potion,Can İksiri,

elle.csv:    orijinal,ceviri
    Tam satır eşleşirse yapay zekaya hiç sorulmadan bu çeviri kullanılır.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Term:
    source: str
    target: str
    note: str = ""

    @property
    def keep(self) -> bool:
        return not self.target or self.target.strip().lower() == self.source.strip().lower()


def _read_csv(path: Path) -> list[list[str]]:
    if not path.exists():
        return []
    for enc in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            text = path.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover
        return []
    sample = text[:2000]
    delim = ";" if sample.count(";") > sample.count(",") else ","
    return [row for row in csv.reader(text.splitlines(), delimiter=delim) if row and any(c.strip() for c in row)]


class Glossary:
    def __init__(self, terms: list[Term] | None = None):
        self.terms = terms or []
        self._compiled = [
            (t, re.compile(rf"(?<![\w]){re.escape(t.source)}(?![\w])", re.I)) for t in self.terms
        ]

    @classmethod
    def load(cls, path: Path) -> "Glossary":
        rows = _read_csv(path)
        terms = []
        for i, row in enumerate(rows):
            if i == 0 and row[0].strip().lower() in ("ingilizce", "kaynak", "source", "english", "orijinal"):
                continue
            src = row[0].strip()
            if not src or src.startswith("#"):
                continue
            tgt = row[1].strip() if len(row) > 1 else ""
            note = row[2].strip() if len(row) > 2 else ""
            terms.append(Term(src, tgt, note))
        # Uzun terimler önce (ör. "Health Potion" "Health"dan önce)
        terms.sort(key=lambda t: -len(t.source))
        return cls(terms)

    def matching(self, texts: list[str]) -> list[Term]:
        if not self.terms:
            return []
        joined = "\n".join(texts)
        return [t for t, rx in self._compiled if rx.search(joined)]

    def __len__(self) -> int:
        return len(self.terms)


def load_overrides(path: Path) -> dict[str, str]:
    rows = _read_csv(path)
    out: dict[str, str] = {}
    for i, row in enumerate(rows):
        if i == 0 and row[0].strip().lower() in ("orijinal", "kaynak", "source"):
            continue
        if row[0].lstrip().startswith("#"):
            continue
        if len(row) >= 2 and row[0] and row[1]:
            out[row[0]] = row[1]
    return out


GLOSSARY_TEMPLATE = (
    "ingilizce,turkce,not\n"
    "# Buraya oyuna özel terimleri yaz. Türkçe kısmı boş bırakılırsa veya aynı yazılırsa çevrilmez.\n"
    "# Health,Can,\n"
    "# Stamina,Dayanıklılık,\n"
)

OVERRIDES_TEMPLATE = (
    "orijinal,ceviri\n"
    "# Yapay zekanın yanlış çevirdiği satırları buraya yaz, bir dahakine bu kullanılır.\n"
)
